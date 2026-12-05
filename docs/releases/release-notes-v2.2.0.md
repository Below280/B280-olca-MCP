# B280-olca-MCP 2.2.0

05/12/2026. Runs on olcaBASIC 0.6 (`olcabasic>=0.6,<0.7`).

## The version 1 tools are taken out

The 36 typed tools of version 1 (`create_process`, `calculate` and the rest), kept behind `OLCA_MCP_LEGACY_TOOLS=1` in 2.0 and 2.1, are gone. They called the engine directly and skipped every rule the language enforces. The server now offers `olcabasic_run`, `olcabasic_help` and `olcabasic_reset`, and `python_exec` when the user switches it on (`OLCA_MCP_ALLOW_PYTHON=1`: off by default, every call logged, writes only in `00:` folders and never on background data, and anything it touches marked out of date until it is rebuilt and validated). A call to an old tool name says to use `olcabasic_run`. `OLCA_MCP_LEGACY_TOOLS` does nothing now.

## Refusals name their rule

olcaBASIC 0.6 gives every rule an ID. A refusal in `olcabasic_run`'s reply carries it (`"rule": "BR-01"` in the error, `(rule BR-01)` in the text), and `olcabasic_help` with the topic `rules` lists the rules with where each comes from.

## A trace

With `OLCABASIC_TRACE` naming a file, the server records each tool call and its reply, and olcaBASIC records the program, each line's outcome, each rule that refused, each validation and each calculation, one JSON object a line ([TRACE_SCHEMA.md](https://github.com/Below280/olcaBASIC/blob/main/docs/TRACE_SCHEMA.md)). Off unless set.

## In this repository

- `legacy_tools.py` and its tests are removed; `docs/tools.md` is kept as a record of version 1; `docs/MIGRATION.md` says there is one route.
- Tests: the old flag adds nothing; a v1 tool name gets the hint; a trace holds the call, the program's run and the reply in that order.
