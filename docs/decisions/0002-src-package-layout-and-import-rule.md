# 0002 - The helper as one Python package under src/, and one import rule

Date: 27 November 2026
Status: proposed. Accepted when this pull request is merged.

## Context

Today the helper code lives in four places: `dev` (`notebooks/demo_helper`, the oldest copy), the branch `test/79-topdesk-system-test` (never merged), the handover package we built for CEVA (the newest copy) and one local test copy. The copies drifted apart, and we cannot show that GitHub holds the same code as our handover package.

On `dev` the code hides under `notebooks/`, so CI does not lint it (ruff excludes `notebooks/`) and pytest only sees the template package in `src/project_name`. The helper files import each other by file name (`import pipeline`), and 21 `sys.path` lines on `dev` make that work. Flat imports also make it easy to load a second copy of a module by accident: we saw this in a prototype, when Streamlit started a page.

Our handover package is already built as a real Python package, `src/ceva_helper/`, with 12 commands. It passed its tests on made-up data (318 on 27 November, 327 after the two additions of pull request 2), and on 27 November it gave the same field results on the real export as on 8 November. So the layout is tested. Only GitHub still has the old one.

## Decision

We move GitHub to the package layout in three pull requests:

1. this one: decision records, the client-data check (`tools/check_client_data.py`) and the dependabot pause;
2. the move: `src/ceva_helper`, `tests`, `notebook`, `pyproject.toml` and `uv.lock` from the package, the research code into `research/`, and the template leftovers removed;
3. the documents: front page, `CONTRIBUTING.md`, `docs/handover`, `docs/team`, `docs/repo-setup`.

The layout after pull request 2:

```
src/ceva_helper/        the helper; the only importable package; the code we hand over to CEVA
  __init__.py           docstring only
  draft.py              the draft message (prototype); the only file that sends text to the draft model
  core/                 settings, pipeline, registry.yaml, rules/ (everything a proposal depends on)
  lists/                supplier names, warehouse table, the supplier list (empty on GitHub)
  fields/               the two field models and the words toolkit
  commands/             one module per command, each with main(argv)
  topdesk/              the read-only TOPdesk tool and the fake TOPdesk
  apps/                 the two Streamlit pages and their launcher
tests/                  tests of src/ceva_helper, made-up data only (shipped)
notebook/               the walkthrough notebook, no outputs (shipped)
research/               our own tools, never shipped; they import the helper as ceva_helper
tools/                  repository scripts, never shipped (the client-data check)
docs/                   handover, team notes, decisions, deliverables, meetings
data/                   git-ignored; CEVA data on our laptops only
```

What goes to CEVA: `src/`, `tests/`, `notebook/`, `pyproject.toml`, `uv.lock` and `docs/handover/`. What never goes: `research/`, `tools/` and the rest of `docs/`.

### The import rule

- Import from the package root only: `from ceva_helper.core import pipeline`, or `from ceva_helper.core.pipeline import run`.
- No relative imports. Ruff enforces this with the `TID` rules and `ban-relative-imports = "all"`.
- No `sys.path` lines in `src/`, `tests/`, `research/` or `tools/`. There is one exception: cell 11 of the history notebook `research/notebooks/llm_CEVA_all_cells.ipynb` adds `research/` to the path, because Jupyter starts in the notebook's own folder and `ceva_glossary.py` is one folder up. `research/README.md` explains it.
- No imports inside any `__init__.py`, because `pipeline` reads `CEVA_TEXT_MODE` when it is imported and the TOPdesk tool has to set it first.
- The Streamlit pages also use `ceva_helper.` imports, because Streamlit runs them as `__main__`.
- Research files import the helper as `ceva_helper` and their own neighbours by file name (`import scores`). Pytest adds those folders through `pythonpath`. File names inside `research/` must be unique.

## Alternatives we considered

- **Option A: keep flat files in `helper/` at the root.** Less work and no new commands, but the `sys.path` lines and the double-import risk stay, and the package we already built for CEVA would differ from GitHub again.
- **Wait until after the hand-in.** Our own note of 26 November advised this. We chose to move now, because the package layout is already built and checked on real data, and four drifting copies cost us more each week.
- **One big pull request.** Too much to review in one go. Three pull requests keep each review readable.

## Consequences

- Every helper command changes for the team: `uv run python notebooks/demo_helper/build_simulated_topdesk.py` becomes `uv run ceva-build`. The commands are in decision 0003.
- CI lints and tests the helper for the first time.
- Open branches that touch `notebooks/` conflict with pull request 2. The notebooks work of pull request 80 (now closed) has to be redone on the new layout.
- In this step the supplier list still sits inside the package (`src/ceva_helper/lists/suppliers.py`). On GitHub it is always the empty file. Decision 0004 and the client-data check guard this. Moving the lists to the data folder is a later step.
- On Windows a command that is still running locks its launcher. Close the pages and the fake TOPdesk before `uv sync` or `git pull`.
