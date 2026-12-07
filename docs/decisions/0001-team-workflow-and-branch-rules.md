# 0001 - Team workflow and branch rules

Date: 21 September 2026
Status: proposed. Accepted when this pull request is merged.

## Context

On 21 September `main` was deleted and recreated twice to bring it in line with `dev`. For a while, three team documents were missing from `main`, and the changes skipped review and the checks. At that moment `main` had no rule that required a pull request or an approval, `CODEOWNERS` still held the template placeholders, and nothing stopped a branch from being deleted. We are a team of three, while the template assumes four to six people.

## Decision

We turn on two rulesets in GitHub (Settings, Rules, Rulesets):

- **main:** changes only through a pull request, 1 approval from a code owner who did not push last, stale approvals dismissed, signed commits, the branch must be up to date, and the checks Branch Name, PR Title, Merge Source, Signed Commits, Lint, Format, Test and Docs Build must pass. The branch cannot be deleted or force-pushed. Only "Create a merge commit" is allowed.
- **dev:** changes only through a pull request, 1 approval, stale approvals dismissed, signed commits, and the checks Branch Name, PR Title, Signed Commits, Lint, Format and Test must pass. The branch cannot be deleted or force-pushed.

We also fill in `CODEOWNERS` with our three GitHub names, and we write the team rules in `CONTRIBUTING.md`.

## Where we leave the path, and why

- **1 approval on main instead of 2.** With three people, 2 approvals means everyone must approve every release. The README itself calls that a cage.
- **Merge commits from dev into main instead of linear history.** Squashing `dev` into `main` gives the same work different commit IDs on the two branches, so they drift apart and every later pull request shows old work again. A merge commit keeps both branches in line.
- **Workflow Audit is not required.** It only runs when `.github/` changes, and a required check that never runs would block every other pull request.

## Alternatives we considered

- Two approvals on main: too slow for three people.
- Linear history with squash from dev into main: makes the branches drift, as described above.
- No rules, only agreements: this is what we had on 21 September.

## Consequences

- Nobody can merge their own work without a teammate.
- `main` and `dev` cannot be deleted or rewritten, not even by an admin, because the rulesets have no bypass list.
- Removing a file from `dev` or `main` always needs a reviewed pull request.
- A teammate who has not set up commit signing cannot merge until they do.
