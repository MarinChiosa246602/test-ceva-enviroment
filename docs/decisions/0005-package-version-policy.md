# 0005 - We keep the package versions we tested, and pause dependabot until 15 January

Date: 27 November 2026
Status: proposed. Accepted when this pull request is merged.

## Context

Dependabot moved `dev` to newer packages in November (for example pandas 3.0.6, scikit-learn 1.9.1, numpy 2.5.4, streamlit 1.66.1 and matplotlib 3.11.2). Every real-data number we report was measured before these updates: the field results of 8 November, the draft benchmark of 9 November and the model description for CEVA. The handover package also uses the older set.

A trained model file is tied to its scikit-learn version. A model trained with 1.7.2 is refused under 1.9.1, so every version change means training again on every laptop.

On 27 November the handover package, with its own `uv.lock`, gave the same field results on the real export as on 8 November (for example Category 93.1% right of all and 2.9% wrong). So the package's set is now the tested set.

Two dependabot pull requests are open for the Python packages (#81, a group of minor and patch updates, and #77, pyarrow 26). Both would move `dev` further away from the tested set.

## Decision

1. The tested set is the package's set. Pull request 2 brings the pins and the `uv.lock` of the handover package to GitHub: joblib 1.6.0, matplotlib 3.10.9, numpy 2.2.6, openpyxl 3.1.5, pandas 2.3.3, pyarrow 25.0.1, pyyaml 6.0.3, scikit-learn 1.7.2 and streamlit 1.65.0, with ruff 0.17.1 and pytest 9.1.1 for the checks, on Python 3.12.
2. Dependabot version updates for the Python packages are paused until the hand-in on 15 January 2027. In `.github/dependabot.yml` the `uv` entry gets `open-pull-requests-limit: 0`.
3. Security updates stay on. GitHub's dependabot options reference says that `open-pull-requests-limit` is for version updates only, that 0 disables version updates for that ecosystem, and that security update pull requests have their own fixed limit of 10. Dependabot security updates support `uv` since December 2025. They also need "Dependabot security updates" switched on in the repository settings. We did not use `ignore: dependency-name "*"`, because the same reference marks `ignore` as an option that also changes security updates.
4. GitHub Actions updates stay on, as before (the `github-actions` entry is unchanged).
5. Every version change is its own pull request, also a security fix: a new lock, then rebuild, retrain and rerun the exam on the real export, compare with the 8 November numbers, update the model description, tell CEVA, and note the new set-up fingerprint.
6. We close dependabot pull requests #81 and #77 by hand, with a short comment that points here.

## Alternatives we considered

- **Stay on dependabot's newer set.** The made-up tests pass on it, but none of our real-data numbers were measured with it, and our handover package uses the older set.
- **`ignore` with `dependency-name: "*"`.** It would also block security update pull requests.
- **Delete the `uv` entry.** It also stops version updates, but it is easy to forget to bring it back after the hand-in. A 0 with a dated comment is easier to undo.

## Consequences

- No version update pull requests for the Python packages until 15 January 2027. After that date we set the limit back to 5 in a small pull request.
- A security pull request can still arrive. We treat it as a version change (point 5), and we do not merge it without the real-data rerun.
- Until pull request 2 is merged, `dev` keeps dependabot's newer set. Pull request 2 changes `uv.lock` back, so each laptop trains its field model again after it.
- Dependabot pull request #3 (pdoc) only touches the documentation tool. Pull request 2 of this move gives pdoc its own docs group with a pinned version, so we close #3 then.
