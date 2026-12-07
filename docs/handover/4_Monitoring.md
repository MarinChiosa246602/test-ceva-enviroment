# 4. Monitoring: changes in categories and ticket volumes

Status: built and tested on made-up data (3 Dec 2026). It has not run on your real export yet. The limits below are our proposal, and the owners are roles: you put names to them.

## Why

Your tickets change over time. bol can bring in a new template, Account Support can add or rename a label, and the Q4 peak changes the volume and the mix. The helper learned from the tickets before 1 Jul 2026. When the stream moves away from what the helper learned, it does not fail loudly. It becomes less sure, leaves more fields to the agent, and gets more of the remaining ones wrong. Nobody notices that until the time per ticket goes up.

The command `ceva-monitor` measures the stream every week and compares each week with a reference period. It raises a flag when a limit is crossed. The flag names who acts and what they do.

## 1. What it tracks, per week

A week runs Monday to Sunday and is dated on its Monday. Only full weeks are measured, so a half week at the end of an export never looks like a drop.

| Signal | What it is |
|---|---|
| `tickets` | The number of tickets created in the week |
| `tickets: <Category>` | The number per saved Category. A ticket without a Category counts as `(no Category)` |
| `share: <Category>` | The share of each Category in the week |
| `psi_category` | The population stability index of the Category mix against the reference period (section 2) |
| `share_above_threshold` | The share where the model's Category confidence is at or above its 97% line |
| `mean_confidence` | The model's average Category confidence |
| `share_sent_to_agent` | The share where the helper did not fill the Category itself, so the agent chooses it. This means the field was left empty, or rule and model disagreed and the agent got two choices |
| `share_other_or_unseen` | The share that is "other" or unseen: the catch-all Category (`6. Algemeen`), a Category that never occurred in the reference period, or a bol Type line that is not in the guideline (`registry.yaml`) |
| `threshold_category` | The 97% line in use, so that a retrain is not mistaken for drift |

The four confidence signals need the trained model (`ceva-train`). Without it, the command still tracks volume and mix, and it leaves the confidence signals out. It never writes them as 0.

We monitor the Category, not the Subcategory. There are 7 Categories and more than 30 Subcategories. At about 480 tickets a week, many Subcategories have too few tickets for a weekly share to mean anything. When a Category moves, the per-class view of the evaluation dashboard shows which Subcategory did it.

## 2. How it detects a change

Every week is compared with one fixed **reference period**. By default these are the full weeks within the 8 weeks from `CEVA_TEST_START` (1 Jul 2026). Because 1 Jul is a Wednesday, that gives 7 full weeks, 6 Jul to 23 Aug, and the command prints the weeks it used. The helper never learned from these weeks, and they are the weeks on which its scores were measured. We chose them over the training weeks because the model is more sure on tickets it learned from, which would make every later week look worse than it is. The reference is fixed rather than rolling. A slow drift then keeps growing against it, whereas a rolling window would take the drift in and stop showing it.

Two kinds of comparison are made:

- **The Category mix as a whole.** This is the population stability index (PSI): the sum over the Categories of (share now − share then) × ln(share now / share then). It is 0 when the mix is the same, and it grows with every move, in both directions. A Category that one side lacks is smoothed with a tiny share (0.0001), so a new label gives a large number, not infinity.
- **Each signal on its own.** This is a simple comparison with the reference: the change in share points for a share, the change in confidence, and the ratio for the volume.

## 3. The limits, and why we chose them

Each limit has two levels. **WARN** (yellow) means look at it again next week, and act if it repeats. **ALERT** (red) means act this week. The limits are in `LIMITS` at the top of `src\ceva_helper\commands\monitor.py`.

| Signal | Warn | Alert | Why |
|---|---|---|---|
| Fewer than **150** tickets in the week | (info) | (info) | The week is recorded but not checked. With 150 tickets, a share of 30% has a standard error of about 3.7 points, so an alert at 10 points is still more than 2.5 standard errors. Below that, one share is mostly noise. A normal week has about 480 tickets (25,000 a year), so only holiday weeks or an incomplete export fall below it |
| `psi_category` | ≥ 0.10 | ≥ 0.25 | The usual rule for the PSI, from credit scoring (Siddiqi, *Credit Risk Scorecards*, 2006): below 0.10 no real change, 0.10 to 0.25 a moderate change, above 0.25 a major change. With 7 Categories and about 480 tickets, noise alone gives a PSI of about 0.01 to 0.04 (0.004 to 0.043 in our made-up replay) |
| `share: <Category>`, change in either direction | ≥ 5 points | ≥ 10 points | At 480 tickets a week, a share of 30% has a standard error of about 2.1 points. 5 points is then about 2.4 standard errors (rare by chance), and 10 points about 5 (practically never by chance). An alert also means a real change in workload: at 480 tickets a week, 10 points is about 50 tickets a week of another kind |
| `tickets` (volume), against the reference average | below 70% or above 150% | below 50% or above 200% | Holidays and normal weeks move the volume by about 20 to 30%, so the warning sits outside that range. **The Q4 peak:** bol's November and December peak can push the volume above 150% without anything going wrong. In those weeks a volume warning alone is expected. That is why the volume action says to check whether the change was planned, and why volume alone is never a reason to retrain |
| `share_above_threshold`, drop | ≥ 5 points | ≥ 10 points | The share at or above the line is about 90%. Its standard error at 150 tickets is about 2.4 points, so a 10-point drop is about 4 standard errors. A drop means the emails no longer look like the ones the model learned from |
| `mean_confidence`, drop | ≥ 0.03 | ≥ 0.05 | The confidence of single tickets spreads by about 0.15, so the weekly mean has a standard error of about 0.012 at 150 tickets. A drop of 0.05 is about 4 standard errors |
| `share_sent_to_agent`, rise | ≥ 5 points | ≥ 10 points | This is the cost to the agents directly. 10 points more at 480 tickets is about 50 more tickets a week to fill in by hand |
| `share_other_or_unseen`, rise | ≥ 5 points | ≥ 8 points | Its normal level is about 10% (made-up replay: 5 to 12% per week). A 3-point limit gave false warnings on noise in our replay, so we set 5 / 8 points (2 / 3 standard errors at 150 tickets) |
| `threshold_category` changed since the last recorded week | (info) | (info) | Not drift: someone retrained the model. The share above the line can then jump |

**What is measured, and what is assumed.** The PSI rule is from the literature, and the standard errors follow from the ticket counts. Three numbers in the table are assumptions until your first real replay checks them: that normal weeks move the volume by 20 to 30%, that the confidence of single tickets spreads by about 0.15, and that "other or unseen" sits at about 10% (5 to 12% in the made-up data). On made-up data every ticket was above the line and the helper sent none to the agent, because those emails are much easier than yours. So the confidence limits have only been tested with made-up drops (section 7), not on real weeks.

**How often a false warning comes.** A warning sits at about 2 standard errors. With 7 Categories checked every week, noise alone gives a share warning every few weeks: one in 48 checks in our tests, and none in the 12-week made-up replay. Noise practically never gives an alert. That is why a warning only means looking again.

When the limits turn out too strict or too loose on your real weeks, change `LIMITS`, and write the reason and the date in this section.

## 4. Where it is stored

`ceva-monitor` appends to the same run history that the evaluation dashboard reads (`research\evaluation\README.md` in the repository):

| File | One row per | Columns |
|---|---|---|
| `monitoring.csv` | signal and week | `run_id, run_date, signal_name, value` |
| `monitoring_alerts.csv` | crossed limit | `run_id, run_date, signal_name, value, reference, change, level, owner, action` |

`run_date` is the Monday of the week, and `run_id` is `monitor_<Monday>_ran_<date of the run>`. The files hold counts, shares and label names only. There is no ticket text, Call Number or EAN in them, and a test checks that. A week that is already in `monitoring.csv` is skipped, so running the command twice never doubles a week. The command refuses a file whose columns have changed.

The default folder is `research\evaluation` in the repository. In the handover package, which has no `research` folder, it is `<CEVA_DATA_DIR>\14 Monitoring`. You can also give `--out-dir`. The values come from your tickets, so keep the files where you keep the data folder, never in a public place.

## 5. The flag: who acts, and what they do

**In the handover package** (no dashboard), a crossed limit shows up in two places:

1. **The command's output and exit code.** Every flag is printed with its owner. The command ends with exit code **2** when at least one limit is crossed at alert level, 0 otherwise, and 1 when it could not run. A scheduled task can use the exit code to send an email (section 6).
2. **`monitoring_alerts.csv`** in `<CEVA_DATA_DIR>\14 Monitoring`. It holds one row per flag with the owner and the action, and it opens in Excel. Your Tableau layer can read it next to `monitoring.csv`.

**In the repository** (our team, or whoever takes over the repository), the evaluation dashboard shows the same files:

3. **A banner** in red (alert) or yellow (warning) at the top of every page, for the latest week.
4. **The Monitoring tab.** Pick a week to see every flag with its value, its reference, the owner and the action. Below that are charts of the volume, the PSI with its two limits, the share of each Category, and the confidence signals. The dashboard is not in the handover package. It reads the history in `research\evaluation`, so point `--out-dir` there if you want to see your weeks in it.

The two roles:

- **Model owner (CEVA Data & Analytics):** owns the helper's models, the run history and the retraining.
- **Account Support team lead:** knows the work and the labels, and decides what a ticket should have been.

| Flag on | Owner | 1. Check | 2. Relabel | 3. Retrain |
|---|---|---|---|---|
| Volume (`tickets`) | Team lead | Is it expected: the bol peak or a sale, a new stream, holidays, a TOPdesk or mail outage? If not, tell the model owner | No | No, volume alone is no reason |
| Mix (`psi_category`, `share: <Category>`) | Model owner | The recall of this Category in the last evaluation run (Per class tab); read 20 tickets of the week with the team lead | If the labels or the bol template changed: agree the new label and update the label list | Once 4 weeks of the new mix exist: `ceva-build` on a new export, `ceva-train`, then record an evaluation run |
| Confidence (`share_above_threshold`, `mean_confidence`, `share_sent_to_agent`) | Model owner | The F1 trend in the dashboard; read 20 tickets the helper left to the agent this week | If they are a new kind of request: label at least 50 of them with the team lead | `ceva-train`, record an evaluation run, move the reference period to the new test period |
| Other or unseen (`share_other_or_unseen`) | Team lead | Which Type lines or Categories are new? (`ceva-build` prints the kinds of email it found) | If bol or CEVA introduced them: add them to the guideline (`registry.yaml`) and the label list | Ask the model owner to retrain |
| Too few tickets (info) | Model owner | Does the export hold the whole week? | No | No |
| New 97% line (info) | Model owner | Expected after a retrain | No | Already done: record an evaluation run and move the reference |

After acting, the owner writes what they found in the `--notes` of the next evaluation run (`run_evaluation.py`). The run history then explains the dip.

## 6. How to run it

Run it once a week, after the newest export, in PowerShell in the code folder:

```powershell
$env:CEVA_DATA_DIR = "<your data folder>"
uv run ceva-build
uv run ceva-monitor
```

`ceva-build` rebuilds the simulated TOPdesk from the export. `ceva-monitor` only reads it. It runs the helper in memory on the reference weeks and on the weeks after the last recorded one, and appends the new full weeks. On made-up data it refuses to write into the default history unless you give `--out-dir`, so made-up weeks never mix with yours. With the meaning model, the emails go to Ollama on this laptop only, the same as in `ceva-train`. `--words-only` skips Ollama, and `--rules-only` skips the model, which means no confidence signals.

Useful options (`uv run ceva-monitor --help` shows them all):

| Option | What it does |
|---|---|
| `--dry-run` | Prints the flags and writes nothing |
| `--reference-from 2026-07-01 --reference-weeks 8` | The reference period. After every retrain, move it to the new model's test period |
| `--from 2026-10-05` | The first week to record |
| `--period month` | Months instead of weeks, for a small stream |
| `--out-dir <folder>` | Where the history goes |

**Scheduled.** Windows Task Scheduler can run it every Monday morning: action `powershell.exe`, arguments `-NoProfile -Command "cd C:\ceva-helper\code; $env:CEVA_DATA_DIR='D:\ceva-data'; uv run ceva-monitor; exit $LASTEXITCODE"`. A follow-up step or your monitoring tool then sends an email to the model owner when the exit code is 2. We have not set this up on a CEVA machine.

**See the flags.** In the package: the command's output and `monitoring_alerts.csv`. In the repository: `uv run streamlit run research/evaluation/eval_dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false`, then the Monitoring tab.

## 7. The test: does the alert fire?

We tested it in three ways, all on made-up data, without CEVA's tickets.

**1. Replay of a past period, as it was (the control).** We made 20,000 made-up tickets (`uv run ceva-made-up-data --tickets 20000`), then ran `ceva-build` and `ceva-train --words-only`, and replayed 6 Jul to 27 Sep 2026 against the reference of 6 Jul to 23 Aug (7 full weeks). Result: 12 weeks recorded, about 230 tickets each, no limit crossed, exit code 0. The PSI stayed between 0.004 and 0.043. Nothing changed in that stream, so the monitor must stay quiet, and it did.

**2. The same period on a copy with one Category shifted on purpose.** `research\evaluation\drift_replay.py` copies folder 10, repeats every `Returns` ticket from 7 Sep four times in the copy only (225 tickets added), and runs the monitor on both.

```text
== 1. The past period as it was (control)
Reference: 7 full week(s), 2026-07-06 to 2026-08-23. 12 new week(s) recorded ...: 2026-07-06 to 2026-09-21
  No limit crossed.
== 2. Copy with Returns x4 from 2026-09-07
   225 tickets added to the copy
== 3. The shifted copy
  WARN  2026-09-07  psi_category: 0.1443 (reference 0.0000)
  ALERT 2026-09-07  share: Returns: 0.2162 (reference 0.0921)
  ...
  ALERT 2026-09-21  psi_category: 0.3112 (reference 0.0000)
  ALERT 2026-09-21  share: Returns: 0.3003 (reference 0.0921)

Control exit code 0 (want 0), shifted exit code 2 (want 2): PASS, the alert fires on the shift only.
```

The alert fires in the first shifted week, and only in the shifted weeks.

**3. Automatic tests** (`tests\test_monitor.py`, part of `uv run pytest`). These cover:

- a stable stream (no alert);
- a shifted Category (share and PSI alert);
- a drop in confidence (the three confidence alerts, for the model owner);
- a new Type line and a new label (unseen alert, for the team lead);
- a volume spike;
- a week with too few tickets (recorded, not checked);
- a retrain (threshold info);
- the helper's part with a stub model (rule and model agree: filled; disagree: sent to the agent; below the line: sent to the agent);
- made-up data refused for the default history, and a second run sending only the reference and the new weeks through the helper;
- full weeks only;
- running twice (no week doubled);
- a changed history file (refused);
- the command end to end on a tiny simulated TOPdesk (exit code 0 quiet, 2 on a shift);
- no ticket text or Call Number in the history.

The dashboard's demo history (`research\evaluation\make_demo_history.py`) runs the same monitor on made-up weeks with a shift in the last two. The Monitoring tab then shows the banner and the flags: `docs\dashboard\evidence\DEMO-dashboard-monitoring-tab.png`.

**On your data.** Replay your export once before you rely on the monitor. `uv run ceva-monitor --dry-run` should show few or no flags for Jul to Sep 2026. Then run `drift_replay.py --category "5. Retouren"` to see the alert fire on your own volumes.

## 8. Handover to CEVA

| What | Who at CEVA | When |
|---|---|---|
| Name a model owner and a team lead for the two roles in section 5 | Account Support manager | Before the first run |
| Replay your export once (`--dry-run`), and adjust `LIMITS` if your normal weeks already cross them. Write the reason in section 3 | Model owner | Once |
| Run `ceva-build` and `ceva-monitor` every week, by hand or scheduled | Model owner (or IT for the scheduled task) | Every Monday |
| Read the flags and follow the action | The owner named in the flag | When a flag shows |
| After a retrain: record an evaluation run, and move `--reference-from` to the new test period | Model owner | After every retrain |

**Known limits.**

- The volume and the mix use the **saved** Category. A ticket that is still open has no Category yet, so run the monitor on weeks that are closed. Its tickets otherwise count as `(no Category)`.
- The confidence signals run the helper on every ticket of the period again, so with the meaning model a run takes as long as the embedding of those emails in `ceva-train`.
- The limits are set on made-up data and on the normal weekly noise. They have not yet been checked against a real peak.
- This document is not yet in the handover PDF (`CEVA_SSA_Helper_Documents_2026-11-26.pdf`). Add it at the next PDF build.
- The command is the 13th command of the helper. Decision 0007 proposes it, and it is not agreed yet.
