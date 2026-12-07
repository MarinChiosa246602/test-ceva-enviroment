# SETUP - Where Things Go, And How To Test Them

A companion to the README. Delete this file once your team is set up.

> Our note: the teacher's set-up guide, kept for reference. "The README" in it is [Golden-Path.md](Golden-Path.md),
> next to this file. The tree below is the template's layout. Ours is in the [README](../../README.md) of the
> repository: the package is `src/ceva_helper` (decision 0002), and the template's example package and
> `tests/test_example.py` are gone. We changed the commands below to our package.

## 1 - Repository Layout

Everything in this template goes at the **root of your repository**. The dot-directories are not optional extras. In case it has to be said.

```
your-project/
├── .github/
│   ├── CODEOWNERS                     Who must review what.
│   ├── dependabot.yml                 Dependency update schedule.
│   ├── pull_request_template.md       Pre-fills every new Pull Request.
│   └── workflows/                     GitHub reads ONLY this path.
│       ├── actions-security.yml
│       ├── docs.yml
│       ├── naming-conventions.yml
│       ├── protect-main.yml
│       └── python-quality.yml
├── docs/
│   └── decisions/                     Your decision log.
│       └── 0000-record-architecture-decisions.md
├── src/
│   └── project_name/                  Rename this to your project.
│       ├── __init__.py
│       └── example.py
├── tests/
│   └── test_example.py
├── data/
│   └── .gitkeep                       Contents are gitignored on purpose.
├── .gitignore
├── .pre-commit-config.yaml
├── .python-version                    Which Python uv installs.
├── pyproject.toml                     Dependencies, Ruff, pytest config.
├── uv.lock                            GENERATED. Commit it.
└── README.md                          Rename to Golden-Path.md, write your own.
```

Three things I have noticed students get wrong, and therefore I wrote them below if you need to know:

- **`.github/workflows/` is a fixed path.** A workflow in `workflows/` or `.github/actions/` simply never runs, with no error to tell you. I know. You might know this already but I have dealt with 4th year students simply forgetting this cardinal rule.
- **`uv.lock` is generated, and must be committed.** It does not ship with the template because it depends on your dependencies.
- **`data/` and `models/` are gitignored.** That is deliberate. Datasets and model weights do not belong in git history. Use DVC bucket, or the client's own storage and commit the pointer. Why ? Well there are many things that can happen. Consider ``uses: actions/checkout`` command. It uploads your entire repo to the runner in Github. I once had a student who had a 60+ GB repo complaining about slow Github Actions run-time, and there are other issues: Wasted CI Minutes, Cache Bloat, Slow Pulls, etc..

### Renaming the package

Do this once, before the first commit:

1. Rename `src/project_name/` to your package name, lowercase with underscores.
2. Update `name` in `pyproject.toml`.
3. Update `PACKAGE_DIR` in `.github/workflows/docs.yml` to the same name.
4. Update the import in `tests/test_example.py`.

> Our note: we did this in the move to `src/ceva_helper`. The package is `ceva_helper`, the project name in
> `pyproject.toml` is `ceva-ticket-helper`, `docs.yml` names the modules to document instead of one
> `PACKAGE_DIR`, and `tests/test_example.py` was removed.

## 2 - Testing Locally

Install uv once:

```bash
winget install --id=astral-sh.uv -e               # Windows
curl -LsSf https://astral.sh/uv/install.sh | sh    # macOS, Linux, WSL
```

Then, from the repository root:

```bash
uv sync                      # Creates .venv, installs everything, writes uv.lock.
```

Run each CI job by hand. These are the same commands the pipeline runs, so a green run here means a green run there:

```bash
uv run ruff check .                    # [Lint]
uv run ruff format --check .           # [Format]
uv run python tools/check_client_data.py   # [Test, first step: Check for client data]
uv run pytest                          # [Test]
uv run --group docs pdoc -o site ceva_helper '!ceva_helper\.apps' ceva_helper.apps.launch '!ceva_helper\.lists' ceva_helper.lists.supplier_names ceva_helper.lists.warehouses   # [Docs Build]
uv sync --locked                       # [Lockfile freshness]
uvx zizmor .github/workflows/          # [Workflow Audit]
```

Or in one line, in the order CI runs them:

```bash
uv sync --locked && uv run ruff check . && uv run ruff format --check . \
  && uv run python tools/check_client_data.py \
  && uv run pytest && uv run --group docs pdoc -o site ceva_helper '!ceva_helper\.apps' \
     ceva_helper.apps.launch '!ceva_helper\.lists' ceva_helper.lists.supplier_names ceva_helper.lists.warehouses \
  && uvx zizmor .github/workflows/ && echo "ALL GREEN"
```

> Our note: never run pdoc on the whole `ceva_helper` package. The two pages run their code when they are
> imported, and on a laptop the supplier list can hold CEVA's list. The command above leaves both out, the same
> way as the Docs Build job in `.github/workflows/docs.yml`.

Install the hooks so most of this happens before a commit ever leaves your machine:

```bash
uv run pre-commit install
uv run pre-commit run --all-files      # Run against the whole repo once.
```

### Testing the branch and title rules locally

These two live in `naming-conventions.yml` and cannot run without GitHub. Test the logic directly:

```bash
BRANCH="feature/42-my-thing"
PATTERN='^(feature|fix|docs|refactor|test|patch|hotfix|chore)/[0-9]+-[a-z0-9]+(-[a-z0-9]+)*$'
[[ "$BRANCH" =~ $PATTERN ]] && echo "valid" || echo "invalid"
```

> Our note: this is the pattern of our `naming-conventions.yml`, which also allows `chore/`.

### Audit your own workflows

```bash
grep -rn 'uses:' .github/workflows/ | grep -v '@[a-f0-9]\{40\}'
```

No output means every action is SHA-pinned.

## 3 - Setting Up On GitHub

**Order matters.** Turn on branch protection too early and you lock yourself out of your own empty repository, because you cannot push and you cannot merge.

### Step 1 - Set up commit signing (SSH)

**Set this up before your first commit.**

`main` and `dev` reject unverified commits, so please do this before your first commit !

```bash
# Linux, macOS, WSL, and Windows Git Bash all take the same command.
ssh-keygen -t ed25519 -C "you@example.com" -f ~/.ssh/id_ed25519
```

Windows PowerShell works too, OpenSSH ships with Windows. No Pass is needed:

```powershell
ssh-keygen -t ed25519 -C "you@example.com" -f $HOME\.ssh\id_ed25519
```

Point git at the key you just made, on every OS:

```bash
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/id_ed25519.pub
git config --global commit.gpgsign true
```

Keep the key in the default `~/.ssh/` location. Not inside the repository. A key living inside a repo is well. Not the most secure thing now is it ? `git add .` away from being pushed to GitHub for the world to see.

Then register the **public** key (the `.pub` file, never the other one. Looks like this: `ssh-ed25519 KEY you@example` with GitHub: **Settings, SSH and GPG keys, New SSH key, Key type: Signing Key.** Authentication Key and Signing Key are different dropdowns for the same key, picking the wrong one gets you a key that logs you in but never turns a commit green.

Verify before you rely on it:

```bash
git commit --allow-empty -m "test: verify signing works"
git log --show-signature -1
```

If `user.signingkey` points at a file that does not exist, git fails to sign with no obvious error, it just quietly stops. Check the path is real before blaming GitHub.

If you did not set it up, and you already have unsigned commits on a branch, re-sign the entire thing in one go instead of resetting the branch:

```bash
git rebase --exec "git commit --amend --no-edit -S" origin/dev
```

This replays every commit since `origin/dev` and re-signs each one. Two things that go wrong here:

- **Wrong quotes on Windows.** Single quotes only group arguments in bash. In PowerShell or cmd.exe they do nothing, so the command above gets split on spaces and git chokes on a stray `--amend`. Use double quotes on Windows, as above.
- **"Would make it empty."** If a commit produces no diff against its new parent, because `origin/dev` already has that exact change, `--amend` refuses rather than silently create an empty commit. Confirm that is actually what is happening, then tell it that is fine and move on:


 ```bash
  git commit --amend --no-edit -S --allow-empty
  git rebase --continue
```

Push the rewritten history with a lease, not a plain force, so you fail with a nice big error instead of overwriting a teammate's push you have not seen yet:

```bash
git push --force-with-lease origin HEAD
```

### Step 2 - Create `dev` and make it the default

```bash
git checkout -b dev
git push -u origin dev
```

Then **Settings, General, Default branch**, switch to `dev`. This matters: The default branch is what new Pull Requests target, and you want that to be `dev`, not `main`.

### Step 3 - Let the workflows run once

Open a throwaway Pull Request so every workflow runs and registers its check name. **A status check cannot be marked required until GitHub has seen it run at least once.**

```bash
git checkout -b chore/1-verify-pipelines    # NOTE: rename to patch/1-... if you kept the patch convention
echo "" >> README.md
git commit -am "chore: trigger the pipelines"
git push -u origin chore/1-verify-pipelines
```

Open the Pull Request against `dev` and confirm you see: `Branch Name`, `PR Title`, `Signed Commits`, `Lint`, `Format`, `Test`, `Docs Build`. `Workflow Audit` only appears when `.github/` changes.

### Step 4 - Enable Pages

**Settings, Pages, Build and deployment, Source: GitHub Actions.** Without this, the docs publish job fails on the first push to `main`.

> Our note: in our repository the Docs Publish job is switched off (decision 0004, rule 6), so Pages is not used.
> Docs Build still runs on every pull request.

### Step 5 - Apply the rulesets

**Settings, Rules, Rulesets, New branch ruleset.** One for `main`, one for `dev`, with the settings listed in the README. Do this last.

### Step 6 - Fill in CODEOWNERS

Replace every `@placeholder` with a real GitHub handle. **A handle that does not exist is silently ignored**, so the review requirement quietly stops working with no warning. Verify by opening a Pull Request and checking that the expected reviewer is auto-requested.

## 4 - Proving The Guards Actually Work

Do this once as a team, in week one. It takes twenty minutes and it is the difference between believing the pipeline works and knowing it does. Every one of these should go **red**.

| Test | How | Expected failure |
|---|---|---|
| Branch naming | Push a branch called `my-branch` and open a PR. | `Branch Name` fails with the rename instructions. |
| PR title | Title a Pull Request `updated stuff`. | `PR Title` fails with the Conventional Commits help. |
| Unsigned commit | `git -c commit.gpgsign=false commit --allow-empty -m "test: unsigned"` and push. | `Signed Commits` fails, listing the SHA. |
| Direct merge to main | Open a Pull Request from a `feature/*` branch into `main`. | `Merge Source` fails and tells you to retarget at `dev`. |
| Formatting | Commit a file with odd spacing. | `Format` fails and prints the diff. |
| Missing docstring | Add a public function with no docstring. | `Lint` fails on rule `D103`. |
| Stale lockfile | Add a dependency to `pyproject.toml` without running `uv sync`. | All three quality jobs fail on `uv sync --locked`. |
| Unpinned action | Change a `uses:` line to a `@v7` tag. | `Workflow Audit` fails on `unpinned-uses`. |
| Direct push to main | `git push origin main` from a local commit. | Rejected by the ruleset, before CI even starts. |

If any of these goes green, that guard is not doing what you think it is. Fix it, and [email me - Uther Tlas](mailto:tlas.u@buas.nl?subject=Golden%20Path%20guard%20failure) what went red instead of just quietly patching it.

## 5 - When Something Goes Red

- **Read the log.** Every check in this template prints what went wrong and the command that fixes it. The failure message is the documentation.
- **Reproduce it locally** with the matching command from section 2. Debugging through the Actions tab is slow and emotionally difficult.
- **If a check is wrong rather than you**, that is a decision log entry. Write it in `docs/decisions/`, change the template, and say so in your Post-Project Review and [email me](mailto:tlas.u@buas.nl?subject=Golden%20Path%20guard%20failure) please.

---

**Author:** Uther Tlas ([tlas.u@buas.nl](mailto:tlas.u@buas.nl)) · Internal teaching template.
