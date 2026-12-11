"""
openLCA MCP Server

A thin layer over olcaBASIC. The main tool, olcabasic_run, sends
olcaBASIC code to one persistent Session; olcabasic_help serves the
command reference; olcabasic_reset clears the session's state.

One environment variable adds a tool:
  OLCA_MCP_ALLOW_PYTHON=1   registers python_exec (checked and logged)

The 36 typed tools of version 1, which skipped every rule, were taken
out in 2.2: the server speaks olcaBASIC only.

Requires openLCA running with its IPC server (port 8080 by default,
OLCA_PORT to change it).
"""

import asyncio
import json
import logging
import os
import time

from mcp.server.models import InitializationOptions
from mcp.server import NotificationOptions, Server
from mcp.types import Resource, Tool, TextContent, ToolAnnotations
import mcp.types as types

from olcabasic import Session, registry
from olcabasic.engine.ipc_reference import IPC_PROTOCOL_REFERENCE

from . import __version__
from . import python_exec
from .instructions import ASSISTANT_INSTRUCTIONS
from .openlca_resources import OPENLCA_RESOURCES

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("openLCA-MCP")

# Results larger than this are returned without the structured data
# (the text output still carries the tables).
MAX_REPLY_CHARS = 60_000
# Tables in a reply that is too long are cut to this many rows first.
MAX_ROWS = 50

RUN_DESCRIPTION = """\
Run olcaBASIC code against openLCA, in a session that keeps its state between calls.
1. One statement per line; names in "double quotes"; blocks end with END <word>.
2. Explore with FIND (searches) and SHOW (one thing in detail); PRINT only prints values. Build with MAKE BRIDGE, MAKE PROCESS and MAKE SYSTEM (everything that creates something starts with MAKE; COPY, RENAME and IMPORT change what is there). Analyse with CALCULATE "system" USING "method", then RESULT CONTRIBUTION, RESULT TREE, RESULT FLOWS and the other RESULT queries on the result it leaves open, and SENSITIVITY. PARAMETER name = value makes an openLCA parameter (global at the top level, the process's own inside MAKE PROCESS or BRIDGE, the scenario's value inside SCENARIO); LET is a program variable and never writes to openLCA.
3. The language refuses anything that would build or calculate a wrong model: a background process used without a bridge, an ambiguous or partial name, a changed block run again, a product system that is out of date or failed VALIDATE, a programme rule broken in an EPD. There is no override. Each error gives the line and a hint that says what to type: do that.
4. A program stops at its first error. dry_run=true checks a program without touching openLCA. Use a FOR loop in one program for batch work.
5. The reply is JSON: ok, text, data (the structured result of each command, RESULT queries included), errors, warnings. DELETE needs CONFIRM DELETE ON. Commands that ask a person (PARAMETERISE ... ALL, changing a method olcaBASIC did not make, SHUTDOWN SERVER) only run in the olcaBASIC terminal; INPUT runs here only with a DEFAULT, which it takes.
Call olcabasic_help first for the command list; olcabasic_help with a topic or a command name gives syntax and examples."""

HELP_DESCRIPTION = (
    "The olcaBASIC command reference, straight from the language's command "
    "registry. Without a topic: the rules of the language, the commands "
    "most programs use and the name of every command (short; read it "
    "before the first olcabasic_run). With a topic ("
    + ", ".join(t.lower() for t in registry.TOPICS)
    + ") or a command name (for example 'MAKE PROCESS' or 'RESULT "
    "CONTRIBUTION'): syntax, an example and notes."
)

RESET_DESCRIPTION = (
    "Clear the olcaBASIC session's state: variables, SUBs, folders, "
    "scenarios, last results and CONFIRM DELETE. The openLCA database is "
    "not touched and the connection stays open."
)

PYTHON_DESCRIPTION = (
    "Run Python against the live session, for jobs olcaBASIC has no "
    "command for: reading and calculating are free, and the code may call "
    "R, Fortran or any other program. Writes are checked: they are allowed "
    "only in model folders (top folder starting '00: '), never on "
    "background data; each one is listed in the reply; and every product "
    "system they touch is marked out of date, so olcaBASIC refuses to "
    "calculate it until it is built again and passes VALIDATE (the bridge "
    "rule is checked then too). Numbers the code works out itself are not "
    "olcaBASIC results: say so when you report them. The namespace holds: session (the olcaBASIC Session; "
    "session.run('...') works), engine (its Engine), client (its "
    "olca_ipc.Client, for raw IPC) and o (olca_schema). It shares the "
    "session's connection and lock. why_not_basic is required: name the "
    "olcaBASIC command that was missing or not enough. Every call is "
    "logged to ~/.olcabasic/python_log.jsonl. Output is cut at 20,000 "
    "characters; the time limit is 300 seconds unless "
    "OLCA_MCP_PYTHON_TIMEOUT says otherwise."
)



DEFAULT_RUN_TIMEOUT = 3600


def run_timeout() -> float:
    """Seconds an olcabasic_run program may run before the next line is
    refused (OLCA_MCP_RUN_TIMEOUT, default an hour). Without it, a
    program that never ends would hold the session for good."""
    try:
        value = float(os.getenv("OLCA_MCP_RUN_TIMEOUT", DEFAULT_RUN_TIMEOUT))
    except ValueError:
        return float(DEFAULT_RUN_TIMEOUT)
    return value if value > 0 else float(DEFAULT_RUN_TIMEOUT)


# the tools of version 1, so a call to one can say what to use instead
V1_TOOLS = frozenset({
    "database_info", "list_dq_systems", "set_database_family",
    "list_systems", "list_methods", "system_parameters",
    "global_parameters", "create_global_parameter", "edit_flow",
    "find_unit", "create_flow", "create_bridge", "create_process",
    "edit_process", "delete_entity", "extract_model", "audit_model",
    "validate_system", "create_system", "get_system_links", "calculate",
    "contribution_analysis", "upstream_tree", "find_flow_usage",
    "monte_carlo", "inventory_flows", "data_quality", "scenarios",
    "scenarios_csv", "sensitivity", "sensitivity_csv", "search_processes",
    "search_flows", "chemical_synonyms", "process_details", "help"})


class OpenLCAMCPServer:

    def __init__(self, session: Session = None):
        self.server = Server("openLCA-MCP")
        self.session = session
        self.allow_python = python_exec.enabled()

    # ── the session ──────────────────────────────────────────

    @property
    def lca(self):
        """The engine (the name the v1 server used)."""
        return self.session.engine if self.session is not None else None

    @property
    def client(self):
        return self.session.client if self.session is not None else None

    async def initialise(self) -> bool:
        """Create the one Session of this server process. The server
        starts even if openLCA is not answering yet: the Session tries
        again on each run."""
        port = int(os.getenv("OLCA_PORT", "8080"))
        logger.info(f"Connecting to openLCA on port {port}")
        self.session = Session(port=port)
        if self.session.connected:
            info = self.session.engine.get_database_info()
            logger.info(f"Connected: {info.get('processes', '?')} processes")
        else:
            logger.warning(
                "openLCA is not answering on port %s. The server is running; "
                "start the IPC server in openLCA and try again.", port)
        return True

    # ── tools ────────────────────────────────────────────────

    def tool_list(self) -> list:
        tools = [
            Tool(
                name="olcabasic_run",
                description=RUN_DESCRIPTION,
                inputSchema={
                    "type": "object",
                    "properties": {
                        "code": {
                            "type": "string",
                            "description": "olcaBASIC program text, one "
                                           "statement per line",
                        },
                        "dry_run": {
                            "type": "boolean",
                            "default": False,
                            "description": "Parse and check the program "
                                           "without touching openLCA",
                        },
                    },
                    "required": ["code"],
                },
                annotations=ToolAnnotations(
                    readOnlyHint=False, destructiveHint=True,
                    idempotentHint=False, openWorldHint=False),
            ),
            Tool(
                name="olcabasic_help",
                description=HELP_DESCRIPTION,
                inputSchema={
                    "type": "object",
                    "properties": {
                        "topic": {
                            "type": "string",
                            "description": "A topic or a command name "
                                           "(optional)",
                        },
                    },
                },
                annotations=ToolAnnotations(
                    readOnlyHint=True, destructiveHint=False,
                    idempotentHint=True, openWorldHint=False),
            ),
            Tool(
                name="olcabasic_reset",
                description=RESET_DESCRIPTION,
                inputSchema={"type": "object", "properties": {}},
                annotations=ToolAnnotations(
                    readOnlyHint=False, destructiveHint=False,
                    idempotentHint=True, openWorldHint=False),
            ),
        ]
        if self.allow_python:
            tools.append(Tool(
                name="python_exec",
                description=PYTHON_DESCRIPTION,
                inputSchema={
                    "type": "object",
                    "properties": {
                        "code": {"type": "string",
                                 "description": "Python source"},
                        "why_not_basic": {
                            "type": "string",
                            "description": "The olcaBASIC command that was "
                                           "missing or not enough",
                        },
                    },
                    "required": ["code", "why_not_basic"],
                },
                annotations=ToolAnnotations(
                    readOnlyHint=False, destructiveHint=True,
                    idempotentHint=False, openWorldHint=True),
            ))
        return tools

    def instructions(self) -> str:
        return ASSISTANT_INSTRUCTIONS

    # ── tool calls ───────────────────────────────────────────

    def call_tool(self, name: str, arguments: dict) -> str:
        """Run a tool and return the text of its reply. With a trace
        (OLCABASIC_TRACE), each call and its reply are recorded in it,
        around the records the Session writes for the program."""
        tracer = getattr(self.session, "tracer", None)
        if tracer is None:
            return self._call_tool(name, arguments)
        started = time.monotonic()
        tracer.write("mcp_call", tool=name, arguments=arguments)
        reply = self._call_tool(name, arguments)
        tracer.write("mcp_reply", tool=name, reply=reply,
                     seconds=round(time.monotonic() - started, 3))
        return reply

    def _call_tool(self, name: str, arguments: dict) -> str:
        """Run a tool and return the text of its reply."""
        arguments = arguments or {}
        if not isinstance(arguments, dict):
            return json.dumps({"error": "The tool's arguments are an object "
                                        "of named values."})
        for key in ("code", "topic", "why_not_basic"):
            value = arguments.get(key)
            if value is not None and not isinstance(value, str):
                return json.dumps({
                    "ok": False,
                    "error": f"'{key}' is text, not "
                             f"{type(value).__name__}.",
                    "hint": f"Pass {key} as one string; a program's lines "
                            f"are separated by newlines."})
            if value is not None:
                # a lone surrogate cannot be written out as UTF-8: the
                # reply that echoed it would fail on the way back
                arguments[key] = value.encode(
                    "utf-8", "replace").decode("utf-8")
        if name == "olcabasic_help":
            return self._help(arguments.get("topic") or "")
        if self.session is None:
            return ("The server is still starting and has no session yet. "
                    "Try again in a moment.")
        if name == "olcabasic_run":
            return self._run(arguments.get("code", ""),
                             bool(arguments.get("dry_run", False)))
        if name == "olcabasic_reset":
            self.session.reset()
            return ("Session state cleared: variables, SUBs, folders, "
                    "scenarios, last results, the active EPD and CONFIRM "
                    "DELETE. The database was not touched.")
        if name == "python_exec" and self.allow_python:
            result = python_exec.run(self.session, arguments.get("code", ""),
                                     arguments.get("why_not_basic", ""))
            return json.dumps(result, indent=1, default=str)
        return json.dumps({
            "error": f"Unknown tool: {name}",
            "hint": self._unknown_tool_hint(name),
        })

    def _unknown_tool_hint(self, name: str) -> str:
        if name == "python_exec":
            return ("python_exec is switched off. The user can switch it on "
                    "by setting OLCA_MCP_ALLOW_PYTHON=1 for the server.")
        if name in V1_TOOLS:
            return (f"'{name}' was a tool of version 1, taken out in 2.2. "
                    f"Use olcabasic_run: olcabasic_help lists the "
                    f"commands.")
        tools = ["olcabasic_run", "olcabasic_help", "olcabasic_reset"]
        if self.allow_python:
            tools.append("python_exec")
        return f"The tools are {', '.join(tools[:-1])} and {tools[-1]}."

    def _run(self, code: str, dry_run: bool) -> str:
        if not (code or "").strip():
            return json.dumps({
                "ok": False, "text": "", "data": [], "warnings": [],
                "errors": [{"line": 0, "message": "No code was given.",
                            "hint": "Pass olcaBASIC code in 'code'. "
                                    "olcabasic_help lists the commands."}],
            }, indent=1)
        result = self.session.run(code, dry_run=dry_run,
                                  time_limit=run_timeout()).to_dict()
        text = json.dumps(result, indent=1, default=str)
        if len(text) > MAX_REPLY_CHARS:
            # First shorten the long tables (RESULT queries can return
            # thousands of rows); the shape stays the one the Session
            # gives, with rows_omitted saying how many were cut.
            # The tables are the session's own (its last results), so
            # the reply gets shortened copies (2.2.1: they were cut in
            # place, and SAVE RESULTS then wrote 50 rows).
            cut = 0
            shortened = []
            for entry in result["data"]:
                inner = entry.get("result")
                rows = inner.get("rows") if isinstance(inner, dict) else None
                if isinstance(rows, list) and len(rows) > MAX_ROWS:
                    entry = dict(entry, result=dict(
                        inner, rows=rows[:MAX_ROWS],
                        rows_omitted=len(rows) - MAX_ROWS))
                    cut += 1
                shortened.append(entry)
            result["data"] = shortened
            if cut:
                result["rows_omitted"] = (
                    f"{cut} table(s) were cut to their first {MAX_ROWS} "
                    f"rows to keep the reply short. Add TOP n or a filter "
                    f"(CATEGORY, FLOW, OF PROCESS) to the query, or SAVE "
                    f"\"file.csv\" for the whole table.")
                text = json.dumps(result, indent=1, default=str)
        if len(text) > MAX_REPLY_CHARS:
            kept = len(result["data"])
            result["data"] = []
            result["data_omitted"] = (
                f"{kept} structured result(s) were left out because the "
                f"reply would be too long. The text has the tables. Ask for "
                f"less at a time (TOP n, CATEGORIES, MAX n, one command per "
                f"call) to get the data.")
            text = json.dumps(result, indent=1, default=str)
            if len(text) > MAX_REPLY_CHARS:
                result["text"] = (result["text"][:MAX_REPLY_CHARS // 2]
                                  + "\n... [text truncated]")
                text = json.dumps(result, indent=1, default=str)
        return text

    @staticmethod
    def _help(topic: str) -> str:
        topic = (topic or "").strip()
        if not topic:
            return registry.render_overview()
        return registry.render(topic)

    # ── MCP handlers ─────────────────────────────────────────

    def setup_handlers(self):

        async def handle_list_resources(ctx, params):
            return types.ListResourcesResult(resources=[
                Resource(
                    uri="lca://database/info",
                    name="Database Information",
                    description="Overview of the connected openLCA database",
                    mimeType="application/json",
                ),
                Resource(
                    uri="lca://knowledge/instructions",
                    name="LCA Assistant Instructions",
                    description=(
                        "IMPORTANT: Read this first. How to work with the "
                        "user: when to ask, how to present results, how to "
                        "check a model. Short; the rules of the language "
                        "itself are in olcabasic_help."
                    ),
                    mimeType="text/plain",
                ),
                Resource(
                    uri="lca://knowledge/ipc-protocol",
                    name="openLCA IPC Protocol Reference",
                    description=(
                        "Complete JSON-RPC protocol specification for openLCA IPC. "
                        "All 60 methods with parameter formats, response structures, "
                        "curl examples, and known gotchas. Use this to help users "
                        "connect to openLCA from any programming language."
                    ),
                    mimeType="text/plain",
                ),
                Resource(
                    uri="lca://knowledge/openlca-resources",
                    name="openLCA Resources",
                    description=(
                        "Links to databases, documentation, forums, tutorials, "
                        "and training courses. Use when someone asks where to "
                        "learn openLCA, find data, or get help."
                    ),
                    mimeType="text/plain",
                ),
            ])

        self.server.add_request_handler(
            "resources/list", types.PaginatedRequestParams, handle_list_resources
        )

        async def handle_read_resource(ctx, params):
            uri = str(params.uri)

            if uri == "lca://database/info":
                if self.lca:
                    # under the session's lock and off the event loop, as
                    # the tools are: a program or python_exec may be
                    # using the engine (2.2.1)
                    def read_info():
                        with self.session.lock:
                            return self.lca.get_database_info()
                    info = await asyncio.to_thread(read_info)
                    text = json.dumps(info, indent=2, default=str)
                else:
                    text = json.dumps({"status": "not connected"}, indent=2)
            elif uri == "lca://knowledge/instructions":
                text = self.instructions()
            elif uri == "lca://knowledge/ipc-protocol":
                text = IPC_PROTOCOL_REFERENCE
            elif uri == "lca://knowledge/openlca-resources":
                text = OPENLCA_RESOURCES
            else:
                text = f"Unknown resource: {uri}"

            return types.ReadResourceResult(
                contents=[
                    types.TextResourceContents(
                        uri=params.uri, mimeType="text/plain", text=text
                    )
                ]
            )

        self.server.add_request_handler(
            "resources/read", types.ReadResourceRequestParams, handle_read_resource
        )

        async def handle_list_tools(ctx, params):
            return types.ListToolsResult(tools=self.tool_list())

        self.server.add_request_handler(
            "tools/list", types.PaginatedRequestParams, handle_list_tools
        )

        async def handle_call_tool(ctx, params):
            name = params.name
            arguments = params.arguments or {}
            try:
                # openLCA calls can take minutes: keep the event loop free.
                # The Session lock keeps the calls themselves in order.
                text = await asyncio.to_thread(self.call_tool, name, arguments)
            except Exception as e:
                logger.error(f"Tool {name} failed: {e}", exc_info=True)
                text = json.dumps({"error": str(e), "tool": name})
            return types.CallToolResult(
                content=[TextContent(type="text", text=text)])

        self.server.add_request_handler(
            "tools/call", types.CallToolRequestParams, handle_call_tool
        )

    # ── server lifecycle ─────────────────────────────────────

    def initialization_options(self) -> InitializationOptions:
        return InitializationOptions(
            server_name="openLCA-MCP",
            server_version=__version__,
            capabilities=self.server.get_capabilities(
                notification_options=NotificationOptions(),
                experimental_capabilities={},
            ),
        )

    async def run(self):
        await self.initialise()
        self.setup_handlers()
        logger.info("openLCA MCP server %s ready (%d tools)", __version__,
                    len(self.tool_list()))

        from mcp.server.stdio import stdio_server

        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.initialization_options(),
            )


def main():
    server = OpenLCAMCPServer()
    try:
        asyncio.run(server.run())
    except KeyboardInterrupt:
        logger.info("Server stopped")


if __name__ == "__main__":
    main()
