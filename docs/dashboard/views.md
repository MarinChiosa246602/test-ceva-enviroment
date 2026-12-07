# Model-evaluation dashboard: proposed views

Status: **proposal for Patrick and Inga to react to** (Marin leads). Nothing here is agreed yet.
The model is the Category / Subcategory field helper (rule + words model + bge-m3 meaning model,
combined by `check_each_other()`). A working draft of every view runs locally:
`uv run streamlit run research/evaluation/eval_dashboard.py` (pick *Demo (made up)* until real runs exist).

| View | Content | Notes |
|---|---|---|
| Trend | Micro F1 for Category and Subcategory over dated runs, two lines per chart | Hover shows method, model, rules and test-set version of each run |
| Per class | Precision, recall and support per class for one run, plus one class across runs | Sorted by support; minimum-support filter (default 20) for the long Subcategory tail |
| Coverage | Share of test tickets the helper fills in itself, per run, per level | Next to the F1 chart, so a higher F1 from leaving more fields empty is visible |
| Monitoring | Flags of the chosen week (who acts, what they do), tickets per week, PSI of the Category mix with its limits, share per Category, the helper's confidence signals | Written weekly by `ceva-monitor` into `monitoring.csv` and `monitoring_alerts.csv`; a banner on every page shows the latest week's flag. See [4_Monitoring.md](../handover/4_Monitoring.md) |
| Run history | Every run with its versions, thresholds, scores and code commit | The evidence that every run is recorded with its versions |

Every chart has a two-line note ("What it shows", "If it drops") from
[chart-notes.md](chart-notes.md).

## Decisions to take

1. **Empty fields (below the 97% line).** The helper leaves a field empty when it is not sure, and
   the agent fills it in. Proposal: report both, with the first as the headline:
   - *F1 on filled tickets*: how often a field the helper fills is right.
   - *F1 on all tickets*: an empty field counts as a miss (it lowers recall) but not as a wrong
     answer (it does not lower precision). This is the rule the research scripts already use.
   The dashboard has a switch between the two, and shows coverage next to them.
   Note: with one label per ticket, micro F1 on filled tickets equals the share right on those
   tickets, so the per-class precision and recall carry the real detail.
2. **How the Subcategory is scored.** Proposal: on its own, by name, whatever the Category says
   (so a right Subcategory under a wrong Category still counts as right). A name that exists under
   two Categories (Informatievoorziening) is one class. This rule is in the chart note.
3. **Threshold and coverage per level.** The helper sets a separate 97% line for the Category
   (0.567 on 8 Nov) and the Subcategory (0.628), so the run record keeps a threshold and a coverage
   per level instead of one each.
4. **"Prompt version".** The helper has no LLM prompt. Proposal: the field holds the rules build
   (`made_on` of `learned_rules.json`), and a separate `method` column says which combination ran
   (rules only, words model, ensemble, and so on).
5. **Test set.** There is no frozen test-set file: the test set is "tickets from 1 Jul 2026 in a
   given export". Proposal: the version names the export and the start date, e.g.
   `export 2026-10-05, test from 2026-07-01`. The dashboard shows one test set at a time, because
   runs on different test sets cannot be compared.
6. **Tableau or Streamlit.** Who owns the Tableau layer (bol or CEVA) is still open. The run history
   is plain CSV, so Tableau can read it as is; the Streamlit dashboard works today either way.
