# Research code

These are the team tools we use to test and explain the helper. They are never shipped to CEVA.
The client package is `src/`, `tests/`, `notebook/` and `docs/handover/`.

## What is here

| Path | What it does | What it needs |
|---|---|---|
| `compare_rules_vs_words.py` | The fair exam of Category and Subcategory: our rules, the words model and the combinations A, B and C, on the same test tickets | the export in the data folder |
| `embed_vs_words.py` | The same exam with the meaning model (bge-m3) and the ensemble | the export, and Ollama with the embedding model |
| `data_quality.py` | The data quality check: 41 rules over 9 dimensions, counts only | the export and the reference files |
| `ceva_glossary.py` | Dutch to English word list for the labels (no free text) | nothing |
| `benchmark_messages/` | The draft benchmark: contestants, scores, the frozen ruler, the run script, the made-up set and the counts-only results of 9 and 27 Nov, plus the counts-only results of the first closure code test (28 Nov) | folder 11 for the real set; Ollama for the models and the meaning score |
| `benchmark_messages/model_comparison_2026-11-28.md` | One page with every model we ran on the draft benchmark (3B to 70B) and which one fits where | nothing, it is a results page |
| `benchmark_messages/BENCHMARK_EXPLAINED.md` | Every check of the draft benchmark with its formula, weak point and a made-up example; the four bars; the extra checks; what we can and cannot trust yet | nothing, it is an explanation page |
| `benchmark_messages/run_extra_checks.py` (+ `benchmark_checks.py`) | Extra checks: Wilson and bootstrap ranges, McNemar (p-value range from counts, exact from a local per-ticket file), ruler vs hand labels with kappa, chrF and ROUGE-L, error analysis, people/judge agreement; results in `extra_checks_2026-11-29.md` | nothing for the counts-only and made-up checks; a local per-ticket file or ratings file for the rest |
| `benchmark_messages/check_kind_hint.py` | Counts-only check of the kind-first run of 26 Nov: is the hint the limit? | the files of that run and folder 11 in the data folder |
| `evaluation/` | The run history of the Category and Subcategory helper (three CSV files, ignored by git) and its Streamlit dashboard, with a *Live from TOPdesk* view that uses API data only; see [evaluation/README.md](evaluation/README.md) | a per-ticket predictions file to add a run; nothing to see the made-up demo |
| `learn_pipeline/` | Five practice scripts, one per engine step, on made-up emails | nothing |
| `notebooks/` | Two early notebooks, kept as history | see `notebooks/README.md` |
| `tests/` | Tests of the benchmark, and the live-mode guard of the two exam scripts, on made-up data | nothing |

## How to run

From the top folder of the repository, after `uv sync`. Set `CEVA_DATA_DIR` to your data folder first
for anything that reads the export.

```powershell
uv run python research/learn_pipeline/step2_clean_email.py
uv run python research/compare_rules_vs_words.py --data raw
uv run python research/embed_vs_words.py --data raw --with-our-words --ensemble
uv run python research/data_quality.py
uv run python research/benchmark_messages/run_benchmark.py --data made_up --contestants rules qwen3-4b --no-judge
uv run python research/benchmark_messages/run_extra_checks.py
uv run pytest research/tests research/evaluation/tests
uv run streamlit run research/evaluation/eval_dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
```

The two exam scripts learn from the export text, so they stop when `CEVA_TEXT_MODE` is `live`.
They save their counts next to themselves (`research/results_raw.json` and so on). Git ignores
those files, so a made-up result is never committed by accident.

The benchmark always needs Ollama for the meaning score, also with `--no-judge`. Without Ollama it
stops with one line that says so.

On made-up data only `--data made_up` works. The real set (`--data real`) and `check_kind_hint.py`
need folder 11 as we made it from CEVA's export. The made-up folder 11 of `ceva-made-up-data` only
holds the draft examples, so `load_real` stops there with a message that names the missing columns.

## Rules for this folder

- Import the helper as a package, for example `from ceva_helper.core.pipeline import read_form`.
  Never copy helper code in here.
- A research file may import a file next to it by its plain name (`import scores`,
  `import compare_rules_vs_words as cmp`). Python finds it because a script's own folder is on the
  import path. pytest finds it through `pythonpath` in `pyproject.toml`.
- Module names must be unique in the whole of `research/`, and must not be the name of a package
  we install. pytest puts `research/` and `research/benchmark_messages/` on one path.
- No `sys.path` lines. There is one exception, the bridge in `notebooks/llm_CEVA_all_cells.ipynb`
  (cell 11): Jupyter starts in `research/notebooks/`, and `ceva_glossary.py` is one folder up.
- A results file next to a script holds counts and percentages only. Per-ticket files go to the
  data folder and never into git.
- Smoke runs and tests use made-up data only.

## The frozen ruler of the draft benchmark

`benchmark_messages/ruler.py` holds the sign-off rule of the 9 Nov 2026 run. `scores.py` uses it to
cut the agent's ask out of the real message, which is the answer key. The helper has a newer rule
now: a line with only "[name]" counts as a sign-off. The ruler stays as it was, so the 9 Nov numbers
come out again from the cached drafts. New model drafts can differ a little, because the helper now
uses its newer rule to clean the examples it gives the model.

Change the ruler only on purpose, in its own pull request, and run the benchmark again.

## The kind-first test (26 Nov)

`qwen3-4b-kind` is an extra contestant. The same Qwen model first picks the kind of question, with
the usual kind for the request type and site as a hint, and then writes the sentence. In the helper
this mode is off by default (`ceva_helper.draft.first_message(..., kind_mode=False)`), so the helper
writes the same drafts as before. The two Qwen rows always use the default Qwen tag, not
`CEVA_DRAFT_MODEL`, so a row name always says which model ran.

The result files of the 26 Nov run are not in the repo yet, because the team has not agreed on them.

## Qwen3-8B rows (10 Dec)

`qwen3-8b` (Ollama, 4-bit GGUF), `qwen3-8b-vllm` and `qwen3-8b-awq-vllm` (a local vLLM server, [decision 0008](../docs/decisions/0008-draft-on-a-local-vllm-server.md)) are benchmark rows, like the others they use fixed model ids and not `CEVA_DRAFT_MODEL`. The two `-vllm` rows need `CEVA_DRAFT_BACKEND=vllm` (and `VLLM_URL` if it is not `http://127.0.0.1:8000`); the results file records `draft_backend`. They have not been run yet.
