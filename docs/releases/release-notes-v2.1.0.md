# B280-olca-MCP 2.1.0

Released 02/12/2026. Runs on olcaBASIC 0.5.0 (`olcabasic>=0.5.0,<0.6`).

## What changes for an assistant

olcaBASIC 0.5.0 makes the line that writes to openLCA say so:

- `PARAMETER name = value` makes an openLCA parameter: global at the top level, the process's own inside `MAKE PROCESS` or `BRIDGE`, the scenario's value inside `SCENARIO`.
- `LET` is a program variable and never writes to openLCA. A `LET` variable used in an amount goes in as a fixed number, with a NOTE. `LET` inside `MAKE PROCESS`, `BRIDGE` and `SCENARIO` is refused, with the fix.
- `INPUT` runs through the MCP only with a `DEFAULT`, which it takes, and a NOTE says so.
- New: numbered lists with `TOP n` and `SAVE`, `INPUT ... FROM LIST`, `SHOW SYSTEM ... PARAMS FROM "names.csv" SAVE "values.csv"`, `VARY ALL IN PROCESS "name"` and `VARY ALL "text"` in `SENSITIVITY`, and `RESULT("category")` into a variable.

olcaBASIC's [CHANGELOG-0.5.0](https://github.com/Below280/olcaBASIC/blob/main/docs/CHANGELOG-0.5.0.md) lists every change.

## In this repository

- The `olcabasic_run` tool's description says what `PARAMETER` and `LET` do, and that `INPUT` needs a `DEFAULT`.
- `docs/MIGRATION.md`: `create_global_parameter` becomes `PARAMETER name = value`.
- The README's command wording for olcaBASIC 0.4.1's maths (`;` inside brackets; `SQR`, `LOG` and `INT` as in openLCA).
- The test programs use `PARAMETER` where they mean a parameter.
