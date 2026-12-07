# TESTING - Step By Step and Optional

Every command and every expected output below was run against this template. Nothing here is theoretical: If your output differs, something is genuinely wrong and for that. I ask you to please contact me directly to fix it. ([tlas.u@buas.nl](mailto:tlas.u@buas.nl))

Work through **Part A** before you push anything. Work through **Part B** once, as a team, in week one. Takes around 20 mins if you wanna have fun.

> Our note: the teacher's testing guide, kept for reference. We changed the paths and commands to our package
> `ceva_helper` (decision 0002). `SETUP.md` is next to this file.

---

# Part A - Local Tests

## A0 - Set up

```bash
uv sync
```

**Expect**: A `.venv/` directory and a new `uv.lock`. Commit `uv.lock`.

If you see `error in 'egg_base' option: 'src' does not exist`, you deleted `src/` or renamed it without updating `pyproject.toml`.

## A1 - Lint

```bash
uv run ruff check .
```

**Expect**: `All checks passed!`

**Now break it deliberately.** Create `src/ceva_helper/tmp.py`:

```python
"""Module docstring is fine."""


def undocumented(a, b):
    return a + b
```

```bash
uv run ruff check src/ceva_helper/tmp.py
```

**Expect**:

```
D103 Missing docstring in public function
 --> src/ceva_helper/tmp.py:4:5
  |
4 | def undocumented(a, b):
  |     ^^^^^^^^^^^^
  |
Found 1 error.
```

That is the docstring rule the docs build depends on. Delete `tmp.py` before continuing.

## A2 - Format

```bash
uv run ruff format --check .
```

**Expect**: `N files already formatted`

**Break it.** Put `x    =     1` in a file, then:

```bash
uv run ruff format --check --diff .
```

**Expect** a diff and `1 file would be reformatted`. Fix with `uv run ruff format .` - never by hand.

## A3 - Tests

```bash
uv run pytest
```

**Expect**: `1 passed`

> Our note: in our repository this runs 427 tests (28 Nov 2026), and the template's smoke test with `add(2, 2)`
> is gone. To see a test fail on purpose, change the expected value in any `assert`, run `uv run pytest`, and
> change it back.

**Break it.** Change the smoke test to `assert add(2, 2) == 5`:

**Expect**:

```
E       assert 4 == 5
E        +  where 4 = add(2, 2)
FAILED tests/test_tmp.py::test_broken - assert 4 == 5
```

Revert it.

## A4 - Docs build

```bash
uv run --group docs pdoc -o site ceva_helper '!ceva_helper\.apps' ceva_helper.apps.launch '!ceva_helper\.lists' ceva_helper.lists.supplier_names ceva_helper.lists.warehouses
```

**Expect**: A `site/` directory containing `index.html`. Open it in a browser; your docstrings should be there.

> Our note: this is the module list of the Docs Build job in `.github/workflows/docs.yml`. It leaves out the two
> pages and the supplier list on purpose; never run pdoc on the whole `ceva_helper` package.

**Break it.** Use a module name that does not exist:

```bash
uv run --group docs pdoc -o site wrong_name
```

**Expect**: `ValueError: No modules found matching spec: wrong_name`

This is the error you get if you rename a module without updating the module names in `.github/workflows/docs.yml` (the template had one `PACKAGE_DIR` there). Note that pdoc takes an **importable module name**, not a path.

## A5 - Lockfile freshness

```bash
uv sync --locked
```

**Expect**: `Resolved N packages` and nothing else.

**Break it.** Add a dependency to `pyproject.toml` by hand, without running `uv sync`:

```toml
dependencies = [
    "requests>=2.32",
]
```

```bash
uv sync --locked
```

**Expect**:

```
The lockfile at `uv.lock` needs to be updated, but `--locked` was provided.
To update the lockfile, run `uv lock`.
```

**One of the single most common CI failures.** It means someone edited dependencies and did not commit the lockfile. Fix: `uv sync`, then commit `uv.lock`. Revert your edit before continuing.

## A6 - Workflow audit

```bash
uvx zizmor .github/workflows/
```

**Expect**: `No findings to report. Good job!`

**Break it.** Change a `uses:` line from the pinned SHA to `actions/checkout@v7`:

**Expect**:

```
error[unpinned-uses]: unpinned action reference
  --> .github/workflows/python-quality.yml:38:15
   |
38 |         uses: actions/checkout@v7
   |               ^^^^^^^^^^^^^^^^^^^ action is not pinned to a hash
   |
   = help: audit documentation → https://docs.zizmor.sh/audits/#unpinned-uses
```

Restore the SHA. You can also audit by hand:

```bash
grep -rn 'uses:' .github/workflows/ | grep -v '@[a-f0-9]\{40\}'
```

No output means everything is pinned.

## A7 - Pre-commit hooks

```bash
uv run pre-commit install
uv run pre-commit run --all-files
```

The first run downloads the hook environments and takes a few minutes. **Expect** every hook to report `Passed`.

Now test the three guards that exist to stop real accidents.

**Committing straight to a protected branch:**

```bash
git checkout dev
uv run pre-commit run no-commit-to-branch --hook-stage pre-commit
```

**Expect**: `don't commit to branch.....Failed`

**A model file in git history:**

```bash
head -c 6000000 /dev/urandom > big_model.pkl
git add -f big_model.pkl
uv run pre-commit run check-added-large-files --all-files
```

**Expect**: `big_model.pkl (5860 KB) exceeds 5000 KB.`

Clean up: `git rm --cached big_model.pkl && rm big_model.pkl`

**A committed credential:**

```bash
printf -- "-----SOMEKEY(REPLACE-THIS-WITH-AN-ACTUAL-KEY)-----" > deploy.key
git add -f deploy.key
uv run pre-commit run detect-private-key --all-files
```

**Expect**: `Private key found: deploy.key`

Clean up: `git rm --cached deploy.key && rm deploy.key`

## A8 - Branch and title rules

These two live in a workflow, but the logic is a regex you can test directly:

```bash
PATTERN='^(feature|fix|docs|refactor|test|patch|hotfix|chore)/[0-9]+-[a-z0-9]+(-[a-z0-9]+)*$'
for b in feature/42-gaze-heatmap-export my-branch Feature/42-thing feature/thing; do
  [[ "$b" =~ $PATTERN ]] && echo "valid   $b" || echo "invalid $b"
done
```

**Expect**: The first valid, the other three invalid.

## A9 - Everything at once

The full chain, in the order CI runs it:

```bash
uv sync --locked \
  && uv run ruff check . \
  && uv run ruff format --check . \
  && uv run python tools/check_client_data.py \
  && uv run pytest \
  && uv run --group docs pdoc -o site ceva_helper '!ceva_helper\.apps' ceva_helper.apps.launch \
     '!ceva_helper\.lists' ceva_helper.lists.supplier_names ceva_helper.lists.warehouses \
  && uvx zizmor .github/workflows/ \
  && echo "ALL GREEN"
```

> Our note: we added our client-data check (decision 0004), and the repeated `ruff check` line is now the format
> check.

If this prints `ALL GREEN`, your Pull Request will pass. Run it before every push.

---

# Part B - GitHub Tests

Run these **after** the setup in `SETUP.md`, once the rulesets are applied. Each one should go **red**. A guard nobody has watched on fire is a guard nobody trusts.

## B1 - Branch Name

```bash
git checkout -b my-branch
git commit --allow-empty -m "test: branch naming"
git push -u origin my-branch
```

Open a Pull Request against `dev`.

**Expect**: `Branch Name` fails. The log prints the expected format, the valid types, and the `git branch -m` commands to rename. Read it - that is the documentation.

## B2 - PR Title

On a correctly named branch, open a Pull Request titled `updated stuff`.

**Expect**: `PR Title` fails with the Conventional Commits help. Edit the title in the GitHub UI; the check re-runs automatically, no new push needed.

## B3 - Signed Commits

```bash
git checkout -b patch/1-unsigned-test
git -c commit.gpgsign=false commit --allow-empty -m "test: unsigned commit"
git push -u origin patch/1-unsigned-test
```

**Expect**: `Signed Commits` fails, listing the short SHA, the author, and the first line of each unverified commit. The log includes both the signing setup and the `git rebase --exec` command to re-sign what is already there.

Cross-check in the GitHub UI: The commit shows **Unverified** next to it.

## B4 - Merge Source

From a `feature/*` branch, open a Pull Request targeting **`main`** instead of `dev`.

**Expect**: `Merge Source` fails and tells you to retarget at `dev`. Use the **Edit** button next to the Pull Request title to change the base branch; the check re-runs.


## B5 - Quality checks on a real Pull Request

Push a commit containing a badly formatted file and a function with no docstring.

**Expect**: `Lint` and `Format` both fail. Ruff findings appear as **inline annotations on the diff**, not just in the log - that is the `--output-format=github` flag doing its job.

## B6 - Workflow Audit

Change a `uses:` SHA to a tag and push.

**Expect**: `Workflow Audit` fails. Note this workflow only runs when `.github/` changes, so it will not appear on most Pull Requests.

## B7 - Direct push to main

```bash
git checkout main
git commit --allow-empty -m "test: direct push"
git push origin main
```

**Expect**: Rejected by the server before CI runs at all:

```
remote: error: GH006: Protected branch update failed
```

If this **succeeds**, your ruleset is not applied. Go back to `SETUP.md` step 5.

## B8 - CODEOWNERS

Open a Pull Request touching a file under a path listed in `.github/CODEOWNERS`.

**Expect**: The matching owner is **automatically added as a reviewer**.

If nobody is requested, a handle in `CODEOWNERS` is wrong. **It fails silently** - GitHub does not warn you about a handle that does not exist, it just stops requiring the review. Check it here or not at all.

## B9 - Docs publish

Merge `dev` into `main`.

**Expect**: `Docs Build` runs, then `Docs Publish`, and your documentation appears at `https://<org>.github.io/<repo>/`.

If Publish is skipped, Pages is not set to **GitHub Actions** as its source. `SETUP.md` step 4.

> Our note: in our repository Docs Publish is switched off on purpose (decision 0004, rule 6), so it is always
> skipped. Docs Build still runs, and its built pages stay available as the artifact of that job.

## B10 - Dependabot

**Insights, Dependency graph, Dependabot**, then **Check for updates**.

**Expect**: Pull Requests titled `chore(deps): ...` on branches named `dependabot/uv/...`. Both should pass all checks - `chore` is a permitted commit type, and Dependabot branches are explicitly exempted from the naming rule.

**If `Branch Name` fails on a Dependabot Pull Request**, the exemption in `naming-conventions.yml` has been removed. Put it back, or every dependency update from now on will be blocked.

---

# Part C - Clean Up

Delete the test branches when you are done:

```bash
git push origin --delete my-branch chore/1-verify-pipelines
git branch -D my-branch chore/1-verify-pipelines
```

Close the test Pull Requests. Then record the result: A single line in `docs/decisions/` saying the guards were verified. Welcome to the Path.

---

**Author:** Uther ([tlas.u@buas.nl](mailto:tlas.u@buas.nl)) · Internal teaching template.
