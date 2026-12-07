# Evaluation: run history and dashboard

Every real change to the Category / Subcategory helper (new rules, new model, new test set) gets
one evaluation run. The runs are kept in three CSV files in this folder and shown by a Streamlit
dashboard. The files hold counts and scores only: no ticket text, no Call Number, no EAN.

| File | What |
|---|---|
| `run_evaluation.py` | Scores one predictions file and appends the run to the history |
| `eval_dashboard.py` | The Streamlit dashboard over the history |
| `live_view.py` | The dashboard's *Live from TOPdesk* source (API data only, nothing saved) |
| `monitoring_view.py` | The dashboard's Monitoring tab: flags of the latest week, volume, PSI, mix, confidence |
| `drift_replay.py` | Proves the monitor's alert fires: a past period as it was, then a copy with one Category shifted |
| `make_demo_history.py` | Rebuilds `demo/` with MADE-UP runs and monitored weeks, only to show the layout |
| `runs.csv`, `class_metrics.csv`, `monitoring.csv`, `monitoring_alerts.csv` | The real run history (append-only) |
| `demo/` | Made-up history; never copy it into the real files |
| `tests/` | Tests of the scoring on a hand-computed example and of the refusal rules |

## Add a run

1. Make the per-ticket predictions on the test set, for example:
   `uv run python research/embed_vs_words.py --data raw --model bge-m3 --with-our-words --ensemble`
   (this writes `per_ticket_embed_bge-m3_c.csv` to data folder 10, local only).
2. Score it and record it, with the 97% lines that run printed:

   ```
   uv run python research/evaluation/run_evaluation.py ^
     --predictions "<data folder>/10 Simulated TOPdesk (Plan B)/per_ticket_embed_bge-m3_c.csv" ^
     --method helper_ensemble ^
     --model-version "words + bge-m3 ensemble, <date of the build>" ^
     --prompt-version "rules <made_on of learned_rules.json>" ^
     --test-set-version "export 2026-10-05, test from 2026-07-01" ^
     --threshold-category 0.567 --threshold-subcategory 0.628 ^
     --notes "what changed since the previous run"
   ```

   `--method` picks the column pair: `rules`, `words`, `embed`, `ensemble` (a model alone, with its
   97% line), `helper_words`, `helper_embed`, `helper_ensemble` (rule and model check each other,
   as in the helper), or `generic` for any file with `truth_category, truth_subcategory,
   pred_category, pred_subcategory`.
3. Refresh the dashboard.

The runner refuses a run when a version is empty, the run_id already exists, a label is not in
`research/ceva_glossary.py`, or a column is missing. It never rewrites an old row.

## See the dashboard

```
uv run streamlit run research/evaluation/eval_dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

## Live from TOPdesk (API data only)

The third source in the sidebar, *Live from TOPdesk*, reads tickets through the TOPdesk API
instead of the recorded runs, and uses no local data at all:

- tickets from the API only: GET requests, the nine fields of `--no-id`, never the caller;
- rules from the packaged rules file, never `helper_store.sqlite` in the data folder;
- no field models, no supplier list, no draft, no product history;
- nothing written to disk: only the saved and proposed Category and Subcategory per ticket
  and the counts stay in memory, and *Forget login and tickets* drops them.

It only runs when the page answers on this laptop only (the command above). In a plain
PowerShell window:

```powershell
Remove-Item Env:\CEVA_DATA_DIR -ErrorAction SilentlyContinue
$env:PYTHONDONTWRITEBYTECODE = "1"
uv run streamlit run research/evaluation/eval_dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

Open the address in a private browser window, pick *Live from TOPdesk*, fill in the API address
(`https://<host>/tas/api`), the login name of the API account and its application token, the
creation dates and the text mode (`live`), and press *Read the tickets*. Tick
*Use the made-up fake TOPdesk (rehearsal)* to practise without a login.

It shows coverage (how often the helper proposes a Category and a Subcategory) on all tickets
read, and F1, precision and recall on the tickets that have a saved Category and Subcategory in
TOPdesk. On CEVA's test environment those are empty today, so only coverage shows until they are
filled. Live results are a snapshot and are not added to the run history.

The TOPdesk page has the same API-only mode: set `$env:CEVA_API_ONLY = "1"` before
`uv run ceva-topdesk-page`.

With no real runs yet, run `uv run python research/evaluation/make_demo_history.py` and pick
*Demo (made up)* in the sidebar. A yellow banner marks every demo page.

## Schema

`runs.csv`, one row per run:

| Column | Meaning |
|---|---|
| run_id | Unique name of the run (default `<date>_<method>`) |
| run_date | ISO date the run was scored (set automatically) |
| method | Which column pair was scored (see above) |
| model_version | Which model build made the predictions |
| prompt_version | No LLM prompt here: the rules build the method used |
| test_set_version | Export file and test start date |
| threshold_category, threshold_subcategory | The run's 97% lines (empty for rules only) |
| n_tickets | Test tickets with both a true Category and a true Subcategory |
| n_covered_category, n_covered_subcategory | Tickets where the helper filled the field |
| coverage_category, coverage_subcategory | n_covered / n_tickets |
| micro_f1_category, micro_f1_subcategory | Micro F1 on the filled tickets (headline) |
| micro_f1_*_incl_abstain | Micro F1 on all tickets: empty = miss, never a wrong answer |
| git_commit | Commit of the scoring code; `-dirty` when files were changed but not committed |
| notes | What changed since the previous run |

`class_metrics.csv`, one row per run x level x class: `run_id, level (category|subcategory),
class_name, precision, recall, f1, support`. Precision is over the tickets filled with the class,
recall over all tickets that truly have it (empty = miss), support = tickets that truly have it.
The Subcategory is scored on its own, by name.

`monitoring.csv`, one row per signal value: `run_id, run_date, signal_name, value`. `uv run ceva-monitor`
writes it: one row per signal and week, `run_date` = the Monday of the week, `run_id` =
`monitor_<Monday>_ran_<date>`. `monitoring_alerts.csv`, one row per crossed limit: `run_id, run_date,
signal_name, value, reference, change, level (warn|alert|info), owner, action`. The signals, the
limits and their reasons, and who acts on a flag are in
[docs/handover/4_Monitoring.md](../../docs/handover/4_Monitoring.md).

To prove the alert fires on your build: `uv run python research/evaluation/drift_replay.py --out <scratch
folder> --category "5. Retouren"` (exit code 0 = the control replay was quiet and the shifted copy
alerted).

Why flat CSV: Tableau, Excel and the dashboard all read it, it diffs cleanly in git, and it needs
no server. SQLite or a Tableau Hyper extract can come later if the history grows.

Before committing the real CSVs: `.gitignore` ignores `*.csv` and `tools/check_client_data.py`
blocks CSV files that are not on its allow-list, so they need an allow-list entry with a reason.
