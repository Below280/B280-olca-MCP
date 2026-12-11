# B280-olca-MCP 2.2.1

11/12/2026. Runs on olcaBASIC 0.6.4 or later (`olcabasic>=0.6.4,<0.7`); 0.6.5, released with it, adds two fixes to the dry run. From an audit of the server by Gemini, every item checked against the code first. What was real is fixed; what was not is listed at the end.

## python_exec

These matter only where the user has switched python_exec on (`OLCA_MCP_ALLOW_PYTHON=1`).

- **A product system changed from Python is checked again.** olcaBASIC 0.6.3 keeps the systems to validate again by name and reference process; python_exec still added the name alone, which matched nothing, so a system it changed could be calculated without `VALIDATE`. It now adds the system in the form olcaBASIC reads, closes any result open on it, and resets an open EPD's checks.
- **A write whose target can't be read is refused.** If openLCA failed to answer when python_exec asked where an object is, the object was taken as new and the write went ahead.
- **A raw `rpc_call` write needs a type the checks know.** A `data/put` or `data/delete` with no `@type`, or one olca_schema has no class for, went through unchecked; that included deleting a background folder (`Category`). Folders are now left to olcaBASIC (`MKDIR`, `MOVE`, `DELETE FOLDER`).
- **A second global parameter of a name is refused.** openLCA finds a global parameter by its name, so a new one with the name of one already there, put in a `00:` folder, changed what every formula using it reads.
- **An elementary flow made from Python carries olcaBASIC's tag**, so the check that a method has a factor for it (FA-01) covers it.
- **`client.url` is not open**, so the code can't make a second, unchecked client from the address.
- **Model folders are read as olcaBASIC reads them**: a top folder starting `00:`, with or without a space after the colon.
- **The HTTP and socket modules can't be imported** (`socket`, `http`, `urllib`, `requests`, `httpx`, `aiohttp`), nor `importlib`, `builtins` or `inspect`; `subprocess` stays open, for R and Fortran. The address check also takes the port the session uses, where it is not 8080.
- **Without openLCA, python_exec says so.** The server starts before openLCA if it has to; python_exec then tried to use a session with no engine. It now connects first, and if openLCA isn't answering says how to start its IPC server.
- **python_exec is in the trace.** With `OLCABASIC_TRACE` set, each call is recorded with its reason, its writes, the systems it put out of date, and any refusal, so the one file holds the whole session. Writes made after a call timed out, by code still running, are added to the log and the trace when the code finishes.

## The server

- **A long table is cut in the reply only.** To keep a reply short, the server cut result tables to 50 rows in place, which cut the session's own copy too: a `SAVE RESULTS` afterwards wrote 50 rows.
- **`lca://database/info` is read under the session's lock**, off the event loop, as the tools are.
- **The instructions no longer mention the version 1 tools**, which 2.2.0 took out.

## In this repository

- The shortcut suite checks the rule each refusal names, and has cases for the formula rules (FM-01, FM-02) and the database rules (DB-01, DB-02, DB-03). It is the same file as in olcaBASIC's tests.
- The top-level `examples/` folder, transcripts of the version 1 tools, is removed.
- The test suite's fake database and formula reader are the same files as in olcaBASIC's tests, and a test checks that they stay so.
- `tools/agent_test`'s host writes each reply whole and then renames it, as the caller does with requests; it closes its log and the session's open results when it stops, and its prompt names version 2.2.

## Checked and left as they are

- **`get_database_info`** is the engine's method (`engine/explore.py`); the server's calls to it are right.
- **A timed-out call keeps the session until its code finishes.** Python can't stop a thread waiting inside C; the reply says so, and the late writes are now logged.
- **`Session.reset()` is not traced by olcaBASIC itself.** Through the server, `olcabasic_reset` is traced as a tool call.
