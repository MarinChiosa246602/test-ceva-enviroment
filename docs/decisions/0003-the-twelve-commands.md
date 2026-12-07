# 0003 - Twelve commands instead of script paths

Date: 27 November 2026
Status: proposed. Accepted when this pull request is merged.

## Context

On `dev` every job is a script path, for example `uv run python notebooks/demo_helper/build_simulated_topdesk.py`. The path changes each time a file moves, a script only works from the right folder, and the Streamlit pages need a long list of safe options typed by hand. In the package layout of decision 0002 the helper is installed by `uv sync`, so it can offer real commands.

## Decision

The helper has exactly these 12 commands. Each one is a line in `[project.scripts]` of `pyproject.toml` and points at a `main` function:

| Command | Module | Job |
|---|---|---|
| `ceva-check-setup` | `ceva_helper.commands.check_setup` | set-up fingerprint, so everyone runs the same thing |
| `ceva-made-up-data` | `ceva_helper.commands.make_made_up_data` | 2,000 made-up tickets in the export shape |
| `ceva-build` | `ceva_helper.commands.build` | simulated TOPdesk and helper store (folder 10) |
| `ceva-train` | `ceva_helper.commands.train` | the field models |
| `ceva-export-rules` | `ceva_helper.commands.export_rules` | the learned rule tables as one json file |
| `ceva-import-suppliers` | `ceva_helper.commands.import_suppliers` | CEVA's supplier list file into the supplier list (local only) |
| `ceva-warehouse` | `ceva_helper.lists.warehouses` | look up one warehouse spelling |
| `ceva-measure-speed` | `ceva_helper.commands.measure_speed` | time per step on made-up emails |
| `ceva-topdesk-test` | `ceva_helper.topdesk.readonly_test` | the read-only TOPdesk test (GET only, counts only) |
| `ceva-fake-topdesk` | `ceva_helper.topdesk.fake_server` | a made-up TOPdesk on 127.0.0.1 |
| `ceva-app` | `ceva_helper.apps.launch` (`agent_card`) | the agent card page |
| `ceva-topdesk-page` | `ceva_helper.apps.launch` (`topdesk_page`) | the TOPdesk-style read-only page |

Rules:

- Every command also runs as `uv run python -m <module>`. The two page commands also take the page name: `uv run python -m ceva_helper.apps.launch app` and `uv run python -m ceva_helper.apps.launch topdesk-page`. We give that form next to the command where a laptop blocks the `.exe` launchers.
- The two page commands always start Streamlit on 127.0.0.1 with usage statistics off. They refuse any `--server.address` option.
- A new command means: a module in `commands/` (or the area it belongs to) with `main(argv)` and a working `--help`, a line in `[project.scripts]`, a row in the command table of the run guide, and a test.
- We do not rename a command without a new decision record, because CEVA's run guide uses these names.
- For the real TOPdesk test we set `$env:PYTHONDONTWRITEBYTECODE = "1"` first, so the run writes no `.pyc` files.

## Alternatives we considered

- **Keep script paths.** No new names to learn, but every move breaks every guide again.
- **One command with sub-commands (`ceva build`, `ceva train`).** Neater, but it needs a new front end. The 12 separate commands are what we built and tested.

## Consequences

- The run guides, the team notes and the walkthrough notebook use these names (pull request 3).
- Close the pages and the fake TOPdesk before `uv sync` or `git pull`. On Windows a running command locks its launcher, and a reinstall can then fail half way. Repair: close everything and run `uv sync --reinstall-package ceva-ticket-helper` (we have not tested yet that this brings back all 12 commands).
- Running one helper file by its path is no longer the way. Use the command or the `python -m` form.
