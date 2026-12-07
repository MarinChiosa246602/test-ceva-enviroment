# 0007 - A 13th command, ceva-monitor, for monitoring categories and volumes

Date: 3 December 2026
Status: proposed. Accepted when this pull request is merged.

## Context

Categories and volumes change over time, and the helper can get worse without anyone seeing it. We need a weekly check of the ticket stream that CEVA can keep running after the project ends. The evaluation dashboard keeps its run history in `research/evaluation/`, but `research/` is not part of the handover package (decision 0002), so a monitor that lives there would never reach CEVA. Decision 0003 fixes the helper at exactly 12 commands and says that a new command needs a decision record.

## Decision

- The monitor becomes the 13th command, `ceva-monitor` (`ceva_helper.commands.monitor:main`), following the rules of decision 0003: `main(argv)`, a working `--help` that does no work, a line in `[project.scripts]`, a row in the command table of the run guide, and tests (`tests/test_monitor.py`).
- It reads the simulated TOPdesk of `ceva-build` read-only and runs the helper in memory. It appends counts and shares only to `monitoring.csv` (the columns fixed by the evaluation runner) and the crossed limits to a new file, `monitoring_alerts.csv`. Its default folder is the dashboard's run history (`research/evaluation`) in the repository, and `<CEVA_DATA_DIR>/14 Monitoring` in the package.
- The limits, their reasons, the owners and the actions are in [docs/handover/4_Monitoring.md](../handover/4_Monitoring.md).
- The dashboard view (`research/evaluation/monitoring_view.py`) and the replay check (`research/evaluation/drift_replay.py`) stay in `research/`: they are our tools to show and prove the monitor, not part of the helper.

## Alternatives we considered

- **A research script next to the dashboard.** This needs no new command, but CEVA would not get it.
- **Monitoring inside `ceva-build`.** This also needs no new command, but every build would then run the models and write to the history, and the build would stop being only a build.
- **A per-ticket log that the helper writes as it runs.** This would make live monitoring possible, but it would keep ticket data that decision 0004 does not allow.

## Consequences

- The helper has 13 commands. `tests/test_commands.py`, the run guide, `code_README.md` and the front page say 13.
- Decision 0003 stays as it is. This record adds one command and keeps its rules.
- `ceva-monitor` runs the field model on the monitored weeks. With the meaning model, that uses Ollama on the laptop, the same as `ceva-train`.
