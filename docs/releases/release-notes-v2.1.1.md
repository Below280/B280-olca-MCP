# B280-olca-MCP 2.1.1

Released 02/12/2026. Runs on olcaBASIC 0.5.1 (`olcabasic>=0.5.1,<0.6`).

## What changes for an assistant

olcaBASIC 0.5.1 gives each job one command:

- `FIND` searches, `SHOW` gives the detail of one thing, and `PRINT` only prints values. The `PRINT PROCESSES`, `PRINT METHODS`, `PRINT DETAILS` and other list forms are gone; each error says what to type instead (`FIND METHOD ""`, `SHOW PROCESS "x"`).
- `CONTRIBUTION`, `TREE` and `INVENTORY` are gone: `CALCULATE "system" USING "method"`, then `RESULT CONTRIBUTION BY PROCESS`, `RESULT TREE CATEGORY "x"` (now with pedigree scores; `NOQUALITY` leaves them out) and `RESULT FLOWS`.
- `CHECK` is gone: tier 1 is `VALIDATE`, which now ends by saying that whether the results are plausible is for a person to judge.
- Everything that creates something starts with `MAKE`: `MAKE BRIDGE`, `MAKE SYSTEM`, `MAKE PROCESS`, `MAKE FLOW`.
- `STORE RESULT "name"` writes a result into the database; `SAVE` always writes a file. `UNIT GROUP` and `FLOW PROPERTY` are the type words. `FIND PARAMETER` replaces `SHOW GLOBAL PARAMS`.
- New: `COPY <type> "x" AS "y"`, `RENAME <type> "x" AS "y"`, `IMPORT "file.zip"` and `PRINT` with `;`.

olcaBASIC's [CHANGELOG-0.5.1](https://github.com/Below280/olcaBASIC/blob/main/docs/CHANGELOG-0.5.1.md) lists every change.

## In this repository

- The `olcabasic_run` tool's description uses the 0.5.1 commands.
- The instructions resource: tier 1 of checking a model is `VALIDATE`.
- `docs/MIGRATION.md`: `contribution_analysis`, `upstream_tree` and `inventory_flows` become `CALCULATE` then `RESULT ...`; `create_bridge` and `create_system` become `MAKE BRIDGE` and `MAKE SYSTEM`; `global_parameters` becomes `FIND PARAMETER`.
- The test programs use `MAKE BRIDGE`, `MAKE SYSTEM` and `RESULT CONTRIBUTION`.
