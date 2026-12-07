# How we work in this repository

Team: @MohammadaliJaberi244437, @MarinChiosa246602, @PatrickBom233029.
Mentor: Mohsen Davarynejad. These rules follow the teacher's Golden Path in `docs/repo-setup/Golden-Path.md` and `docs/repo-setup/SETUP.md`. Where we changed the path, the reason is in `docs/decisions/`.

## Folder structure

| Folder | What goes in it |
|---|---|
| `src/ceva_helper/` | The helper: the only package we install and ship. |
| `tests/` | Tests of `src/ceva_helper`, made-up data only. They go to CEVA with the code. |
| `notebook/` | The walkthrough notebook, without outputs. It goes to CEVA too. |
| `research/` | Our own tools: exams, the draft benchmark, the data quality check, practice scripts, early notebooks. Never shipped. |
| `tools/` | Scripts for the repository itself, such as the client-data check, with their tests in `tools/tests/`. |
| `docs/handover/` | The documents for CEVA. |
| `docs/team/` | Notes for the team: results, the TOPdesk test, the words toolkit. |
| `docs/decisions/` | Decision log: one short file per decision, numbered (0000, 0001, ...). |
| `docs/repo-setup/` | The teacher's Golden Path, set-up and testing guides. |
| `docs/deliverables/` | Documents we hand in: research proposal, project scope, BRD, risk management, literature review. |
| `docs/meetings/` | Meeting notes and client answers, without real IDs or screenshots of client data. |
| `docs/presentations/` | Slides. Big files go to Teams or OneDrive, with the link here. |
| `data/` | Ignored by git. Client data stays on our own laptops only. |

## The normal flow for every change

1. Every change starts with an issue (a backlog item).
2. Make a branch from `dev`: `type/issue-number-short-description`, for example `docs/25-meeting-notes`.
3. Commit with a signed commit and a Conventional Commit message, for example `docs(meetings): add notes of 23 Sep`.
4. Push your branch and open a pull request into `dev`.
5. At least one teammate reviews and approves. You never approve or merge your own pull request.
6. When all checks are green and it is approved, use "Squash and merge" and delete the branch.

## Names the checks accept

- **Branch name:** `^(feature|fix|docs|refactor|test|patch|hotfix|chore)/[0-9]+-[a-z0-9]+(-[a-z0-9]+)*$`. After the issue number only lower case letters, digits and single hyphens, so `feature/80-mistral-sizes-draft` passes and `feature/80-Test-Mistral-(3B)` fails.
- **Pull request title:** `type(scope): what changed`, where the type is one of `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `patch`, `chore` or `revert`. We keep the whole title at 72 characters or less.
- **Required checks into `dev`:** Branch Name, PR Title, Signed Commits, Lint, Format and Test. Into `main` also Merge Source and Docs Build (decision 0001).

## Keep pull requests small

- One topic per pull request. A teammate should be able to review it in half an hour.
- Moving files and changing them are two different pull requests, so the reviewer sees the real change.
- A change to the draft model or its prompt is its own small pull request, with the benchmark numbers before and after (decision 0006).
- A package version change is its own pull request too, with a rerun on the real export (decision 0005). Never run `uv add` or upgrade a package as a side effect.
- Say in the description what you ran and what you saw. "It works on my machine" is not a test.

## The import rule

The helper is one package, `ceva_helper`. `uv sync` installs it, so every file can import it the same way (decision 0002):

- Import from the package root only: `from ceva_helper.core import pipeline`, or `from ceva_helper.core.pipeline import run`.
- No relative imports (`from . import x`). Ruff stops them.
- No `sys.path` lines in `src/`, `tests/`, `research/` or `tools/`. The one exception is cell 11 of `research/notebooks/llm_CEVA_all_cells.ipynb`, explained in `research/README.md`.
- No imports inside an `__init__.py`. The TOPdesk tool sets `CEVA_TEXT_MODE` before `pipeline` is imported, and an import there would come first.
- A research script imports the helper as `ceva_helper`, and a file next to it by its plain name (`import scores`). Never copy helper code into `research/`.

## Unique module names

pytest puts `research/` and `research/benchmark_messages/` on one import path. So:

- every module name in `research/` is unique in the whole folder;
- no module is named after a package we install or a part of the Python standard library (no `pandas.py`, no `json.py`);
- a new test file gets a name that no other test folder uses, so a failing test is easy to find.

## Commands, not script paths

The helper has 13 commands, such as `uv run ceva-build` and `uv run ceva-app` (decisions 0003 and 0007). Do not run a helper file by its path. A new command needs a module with `main(argv)` and a working `--help`, a line in `[project.scripts]` of `pyproject.toml`, a row in the command table of `docs/handover/3_How_to_run_it_yourself.md`, and a test.

## Settings, not edits

Data folders, model names and addresses are environment variables, read in `src/ceva_helper/core/settings.py`: for example `CEVA_DATA_DIR`, `OLLAMA_URL`, `CEVA_EMBED_MODEL` and `CEVA_DRAFT_MODEL`. Never write your own path or model into the code.

## The client-data guard

`tools/check_client_data.py` looks at what git tracks and stops three things: a filled `src/ceva_helper/lists/suppliers.py` (also a filled list under another name), a data file or archive that is not on its allow-list, and a notebook with outputs. It prints counts and paths only, never a value.

- It runs in CI, as the step "Check for client data" of the Test job.
- It runs before every commit once you have run `uv run pre-commit install`.
- Run it yourself before you push: `uv run python tools/check_client_data.py`.
- It also checks the working copy of `suppliers.py`, so on a laptop with a filled list it fails even when nothing is staged. That is on purpose. Never skip it with `--no-verify`: put the empty file back and keep CEVA's supplier file in `data\03 Reference` instead.

Apart from a `SUPPLIERS` dictionary, it does not read the text of a `.py`, `.md` or `.json` file. A pasted email or a real Call Number in a document is something only the reviewer can catch. The rules are in decision 0004.

## Never commit

- Client data: exports, ticket text, drafts, screenshots, Call Numbers, case numbers, EANs, seller or supplier numbers or names.
- A filled `src/ceva_helper/lists/suppliers.py`. Fill it only on your laptop with `uv run ceva-import-suppliers`, and put the empty file back with `git restore src/ceva_helper/lists/suppliers.py`.
- Anything from the data folder, trained models, caches or local databases (`*.joblib`, `*.npz`, `*.sqlite`).
- A results file with more than counts and percentages.
- Keys, passwords or tokens.
- Notebook outputs. Clear them first (VS Code: "Clear All Outputs", then save).
- Files over 500 KB. Put them on Teams or OneDrive and commit the link.

Use `git add <file>` for the files you mean, and look at `git status` before you commit. `git add -A` picks up everything, also a filled supplier list.

## Moving work to main

- `main` is the version we hand in and present. It only changes through a pull request from `dev` into `main`.
- One teammate must approve it, and all checks must be green.
- Merge it with "Create a merge commit", not squash, so `dev` and `main` stay in line.
- We move work to `main` at agreed moments, for example at the end of a sprint or before a deadline, and we say so in the team chat first.
- If `main` breaks during a demo, a `hotfix/` branch may go straight into `main`. Straight after, bring the same fix into `dev` with a `chore/` branch and a pull request.

## Removing things

- Deleting a file or folder from `dev` or `main` is a normal change. It goes through a branch and a pull request, and a teammate must approve it. Say in the pull request what you remove and why.
- The branches `main` and `dev` can never be deleted, and their history can never be rewritten. GitHub blocks both.
- Never delete and recreate `main` to bring it in line with `dev`. Open a pull request from `dev` into `main` instead.

## For the reviewer

Before you approve, check that:
- the branch name and the pull request title follow the rules;
- the files are in the right folder, and imports follow the import rule;
- there is no client data, no key and no notebook output in the change, also in the text of documents;
- `src/ceva_helper/lists/suppliers.py` is not in the change, or still holds `SUPPLIERS = {}`;
- all checks are green;
- the description says what changed, why, and how it was tested.

## When a rule does not fit

Do not work around it quietly. Write a short decision record in `docs/decisions/` (context, decision, alternatives, consequences), and tell the team and our mentor. The list of records is in `docs/decisions/README.md`.
