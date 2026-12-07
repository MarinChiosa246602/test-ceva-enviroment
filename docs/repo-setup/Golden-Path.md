# Y3 Project - Starter Template

> Replace this line with your project name, client, and team members.

> Our note: this is the teacher's Golden Path guide, kept as it was when we started. Our own front page is the
> [README](../../README.md) of the repository, and where we left the path is in our
> [decision records](../decisions/README.md). Where this guide says "this README", it means this file.
> `SETUP.md` and `TESTING.md` are next to it, in `docs/repo-setup/`.

# *Please do try to read me instead of throwing me into Claude.*

## What a Golden Path Is

A Golden Path is an opinionated, well-documented, supported way of building and shipping software, provided to you so that you do not have to invent it yourself. It is a paved road: A preconfigured, end-to-end route through the common tasks of a project, designed to reduce cognitive load and to let you work safely and in compliance without thinking about it.

The term comes from Frank Herbert's *Children of Dune*. Spotify borrowed it for software, Netflix calls their version the "paved road", and Google and others have their own names for the same idea. What they share is the observation that most teams waste an enormous amount of time solving problems that have already been solved. and more importantly solved *badly*, several times over, by the teammate next to you.

**The value is not the rules. The value is that the boring, repeatable parts are already done for you.**

## Why You Should Follow The Path

- **Reduced cognitive load**: You spend your attention on the client's problem instead of on tooling, configuration, and glue on each new feature.
- **Consistency**: Work looks the same regardless of who did it, which makes review, handover, and troubleshooting far easier.
- **Speed**: Self-service beats waiting. Nobody has to ask permission to start.
- **Security and compliance by default**: Good practice is embedded in the workflow rather than bolted on at the end or audited after the fact.
- **Easier onboarding**: A new team member, a mentor, or a client can find their way around without a guided tour.

## Golden Path, Not Golden Cage

This is the part that matters most, and the part most people get wrong. A Golden Path has four qualities:

- **Divergent**: It is the supported route, not the only possible route. You may leave it but be wary of turning your path towards the desert. ***There is nothing in the desert and no man needs nothing.***
- **Transparent**: Nothing here is magic. Everything is readable, and you are expected to understand what it does rather than treat it as a black box.
- **Extensible**: If your project needs a capability the path does not cover, add it.
- **Customizable**: Adjust it to your project. A computer vision project and a data platform project do not need identical tooling.

The failure is the Golden Cage: A path so rigid that teams either directly fight it or quietly rebel against it. **If the path is getting in your way, that is information, not misbehaviour.** Document the deviation, tell your mentor, and it may well become part of the path for next year's cohort. Fighting the path is how your path improves.

Do note the difference between deviating and ignoring. Deviating or rather adjusting the path is a decision you can defend. Ignoring is what produces the repository nobody can work with six months later.

## What This Template Gives You

The standard components of a Golden Path, mapped to what is actually in this repository:

| Component | Where it lives here |
|---|---|
| Software template | The repository structure, `pyproject.toml`, and the dependency setup. |
| Dependency management | `uv.lock` for reproducible installs, `.github/dependabot.yml` for cooled-down updates. |
| Build and Quality pipeline | `.github/workflows/python-quality.yml`. |
| Deployment and Release pipeline | `.github/workflows/protect-main.yml` and the branch rulesets. |
| Security guidelines | Signed commits, `.github/CODEOWNERS`, secret detection in the pre-commit hooks. |
| Supply chain | SHA-pinned actions, and zizmor auditing in `.github/workflows/actions-security.yml`. |
| Documentation | `.github/workflows/docs.yml`, docstring linting, and this README. |
| Local developer experience | `.pre-commit-config.yaml`, so the pipeline never tells you something your machine could have. |

Everything in that table is a starting point. None of it is sacred. Mix and match but consider that order is born of struggle, but chaos-chaos is effortless.

## What Is Expected From You

The path is paved. What is assessed is that you walked it, or that you can explain why you did not:

- **A single repository** containing the code, the pipelines, and the documentation.
- **A protected `main` branch** that always reflects a working, presentable state.
- **Signed commits** from every team member, so authorship is provable rather than claimed.
- **Pull Requests for every change**, reviewed by at least one teammate.
- **Green pipelines** before anything is merged.
- **A reproducible environment**: A fresh clone plus the documented steps must produce a working project.
- **A decision log** recording where you left the path and why.

Your repository is a deliverable in its own right.

## Branching Strategy

Trunk-based with a single integration branch. Deliberately simple, because a 17-week project with four to six people does not need a more complex branching strategy, but then again who am I to say this is advanced or not. **This is the paved route, and it is the one the pipelines are built around. A different model is defensible, but argue for it before you build it with your teammates.**

### The Branches

| Branch | Purpose | Who writes to it |
|---|---|---|
| `main` | Production. The assessed, demonstrable state of the project. Always working. | Nobody directly. Only via Pull Request from `dev` or perhaps a hotfix pipeline ?. |
| `dev` | Integration. Where finished work lands and is tested together. | Nobody directly. Only via Pull Request from a working branch. |
| `feature/*`, `fix/*`, `docs/*`, `refactor/*`, `test/*`, `patch/*` | Your day-to-day work. Short-lived and disposable. | Well. You do. |

Work flows in one direction: Working branch, then `dev`, then `main`. A pipeline enforces this.

The exception is `hotfix/*`, which may target `main` directly when something breaks during a demonstration or a client session. Merge it back into `dev` straight afterwards, or the two branches drift apart.

### Naming Your Branch

```
<type>/<issue-number>-<short-kebab-case-description>
```

The type must be one of `feature`, `fix`, `docs`, `refactor`, `test`, `patch`, or `hotfix`. The issue number ties the branch to your backlog, which is what makes your Scrum or Kanban board and your repository tell the same story.

**Good:**

```
feature/42-gaze-heatmap-export
fix/58-nan-handling-in-loader
docs/13-business-requirements-document
patch/71-compare-salicon-vs-mlnet
hotfix/94-broken-demo-endpoint
```

**Rejected by the pipeline:**

```
uther-branch          No type, no issue, no description.
feature/HeatmapExport Not kebab-case.
feature/heatmap       No issue number.
Feature/42-heatmap    Type must be lowercase.
new-feature-final-final-2   This one speaks for itself. I hope.
```

### Commit Messages

Conventional Commits:

```
<type>(<optional scope>): <description>
```

```
feat(pipeline): add QR-code reader to inbound stage
fix(loader): handle missing CoC numbers without crashing
docs(readme): document the environment setup
patch(ci): bump ruff to 0.6
```

Your Pull Request title follows the same convention, because that is what ends up in the history when the PR is squashed.

### Signing Your Commits

`main` and `dev` only accept verified commits. Set this up on day one rather than discovering it in week nine.

Many routes to that from SSH to Github Desktop. `SETUP.md`, Step 1, has the SSH route for Linux and Windows.

## Protected Repository Rules

These are the rules themselves; `SETUP.md` covers where to click and in what order. They are listed here so your team can verify them and so a mentor can see what you configured.

### Rules for `main`

- Require a Pull Request before merging.
- Require **2** approvals.
- Require review from Code Owners.
- Dismiss stale approvals when new commits are pushed.
- Require status checks to pass: `Branch Name`, `PR Title`, `Merge Source`, `Signed Commits`, `Lint`, `Format`, `Test`, `Workflow Audit`, `Docs Build`.
- Require branches to be up to date before merging.
- Require signed commits.
- Require linear history.
- Block force pushes.
- Restrict deletions.

### Rules for `dev`

- Require a Pull Request before merging.
- Require **1** approval.
- Require status checks to pass: `Branch Name`, `PR Title`, `Signed Commits`, `Lint`, `Format`, `Test`.
- Require signed commits.
- Block force pushes.
- Restrict deletions.

Adjust the approval counts to your team size. A three-person team requiring two approvals on `main` has effectively required everyone, which is a cage rather than a path for example.

### Code Owners

`.github/CODEOWNERS` decides who must review what. Fill in your team's handles before your first Pull Request. Ownership should follow specialisation: The person who owns the model directory reviews model changes, the person who owns the pipeline reviews pipeline changes.

A Code Owner cannot approve their own Pull Request, which is the point. It forces the pairing that the role specialisation is supposed to produce. Ingenious. If I may say so myself.

## Dependencies

Dependencies are managed with **uv**, and `uv.lock` is committed. That lockfile is what makes your project reproducible:
```bash
uv sync                  # Install everything from the lockfile.
uv add pandas            # Add a runtime dependency.
uv add --dev pytest-cov  # Add a development dependency.
uv run pytest            # Run a command inside the project environment.
uv lock --upgrade        # Deliberately refresh the lockfile.
```

You never need to activate a virtual environment. `uv run` does it for you.

CI runs `uv sync --locked`, which **fails if `uv.lock` no longer matches `pyproject.toml`**. If that check goes red, you edited dependencies without committing the lockfile. Run `uv sync` locally and commit the result.

Dependabot opens grouped update Pull Requests every Monday, configured in `.github/dependabot.yml`. Note the cooldown: Updates are held for seven days, and majors for thirty. When a package release is compromised, the gap between publication and discovery is where the damage happens, so waiting is a feature rather than laziness.

## Supply Chain

Your pipelines run code with access to your repository. Two rules follow from that.

**Every action is pinned to a full commit SHA**, with the version in a trailing comment:

```yaml
- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
```

Action references resolve through git tags, and tags are mutable. Someone who moves a tag on a popular action gets code execution inside every pipeline that trusts it, which has happened in the wild more than once. Believe me. A SHA cannot be moved. Dependabot updates these for you, rewriting both the SHA and the comment, so pinning does not mean freezing.

Audit your own workflows at any time:

```bash
grep -rn 'uses:' .github/workflows/ | grep -v '@[a-f0-9]\{40\}'
```

**Workflows are linted by zizmor**, which catches unpinned references, template injection through untrusted input, over-broad permissions, and credentials left on the runner. It runs in CI and as a pre-commit hook.

Two habits go with this: Grant `permissions: {}` at the top of a workflow and add back only what each job needs, and never put untrusted values such as a branch name or Pull Request title directly into a shell script. Pass them through `env:` instead, again. Follow the path.

## The Pipelines

Five workflows run on your Pull Requests. All of them are in `.github/workflows/`, and all of them are readable. Open them.

| Workflow | What it checks | Fails when |
|---|---|---|
| `naming-conventions.yml` | Branch name and Pull Request title. | Your branch or title does not follow the convention above. |
| `protect-main.yml` | Merge source and commit signatures. | A Pull Request targets `main` from anything other than `dev` or `hotfix/*`, or any commit is unverified. |
| `python-quality.yml` | Ruff lint, Ruff format, pytest, lockfile freshness. | Code has lint errors, is not formatted, tests fail, or `uv.lock` is stale. |
| `actions-security.yml` | The workflows themselves, via zizmor. Only runs when `.github/` changes. | A workflow has an unpinned action, an injection risk, or excessive permissions. |
| `docs.yml` | Documentation build, and publish on `main`. | Docstrings are malformed or the docs fail to build. |

Every one of these can be run on your own machine before you push, and should be. Debugging through the Actions tab is slow and frankly rather depressing after seeing that red checkmark so many times.

## Going Off The Path

When the path does not fit, record the decision rather than working around it silently. Keep short entries in `docs/decisions/` if you want to truly make a difference, numbered and dated:

```
docs/decisions/0001-use-dvc-for-dataset-versioning.md
docs/decisions/0002-drop-docstring-linting-on-notebooks.md
```

Each entry needs four things: The context, the decision, the alternatives you considered, and the consequences. Half a page is plenty. Plenty !

This is not bureaucracy. It is the mechanism by which the path improves, it is the clearest evidence of engineering judgement you can put in front of a mentor or a project lead, and it is what stops your successors repeating a decision you already worked through and lastly consider that engineering decisions are currently more valued than just coding and chugging on with work.

## Measuring Whether It Worked

Golden Paths are supposed to demonstrate value, not just feel tidy. Take a rough baseline in week one and compare at the end. If you care to do so:

- How long from a fresh clone to a working environment.
- How long a Pull Request waits before review.
- How often you merge into `dev`.
- How often `main` is broken, and how long it stays broken.
- Where the team actually lost time, gathered honestly in your retrospectives.

If a rule in this template cost you more than it saved, say so in your Post-Project Review. That is a legitimate finding but I have yet to see chaos beating order in a repo.

## Getting Started

Setup lives in **`SETUP.md`**: Where every file goes, how to rename the package, and the order to wire up GitHub in. That order matters, because applying the branch rules too early locks you out of your own repository.

Once you are set up, work through **`TESTING.md`** as a team. It walks you through breaking each guard on purpose so you have watched it ON fire. A rule nobody has seen work is a rule nobody trusts.

Then replace this README's placeholder sections with your project's own content, rename it, and save it as `Golden-Path.md` for later if you want.

## Definition of Done

A piece of work is **done** when all of the following are true plus whatever criteria you add but this is the ***baseline***:

- The branch is named correctly and linked to a backlog item.
- All commits are signed and follow Conventional Commits.
- All pipelines are green.
- `uv.lock` is committed if dependencies changed.
- Public functions and modules have docstrings, and the docs build cleanly.
- At least one teammate has reviewed and approved the Pull Request.
- It is merged into `dev` and the branch is deleted.

**If it is not on `dev`, it does not exist.** Work sitting on a local branch at the end of a sprint counts for ***nothing***, in this project and in every job you take afterwards. Mark my words. You will be graded on this and perhaps strongly.

## Further Reading

- Platform Engineering, *What are golden paths? A guide to streamlining developer workflows* (Mallory Haigh, January 2025).
- Red Hat, *What is a golden path for software development?* (July 2026).

### "There's a difference between knowing the path, and walking the path" - Morpheus

---

**Author:** Uther Tlas ([tlas.u@buas.nl](mailto:tlas.u@buas.nl)) · Internal teaching template.
