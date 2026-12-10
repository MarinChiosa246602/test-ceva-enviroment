# Decision records

One short file per decision: what we decided, why, what else we looked at, and what it changes. We write one whenever we leave the teacher's Golden Path or make a choice the team has to keep to. Decision 0000 explains the idea.

| No. | Decision | In short |
|---|---|---|
| [0000](0000-record-architecture-decisions.md) | Record architecture decisions | Every change to the template gets a numbered record. |
| [0001](0001-team-workflow-and-branch-rules.md) | Team workflow and branch rules | Rulesets for `main` and `dev`, one approval, signed commits, the required checks, code owners. |
| [0002](0002-src-package-layout-and-import-rule.md) | The helper as one Python package under `src/`, and one import rule | `src/ceva_helper`, `research/`, `tools/`; absolute `ceva_helper` imports only, no `sys.path` lines. |
| [0003](0003-the-twelve-commands.md) | Twelve commands instead of script paths | `ceva-build`, `ceva-app` and ten more, each also as `python -m`. |
| [0004](0004-client-data-rules.md) | Client data never reaches GitHub, and a check that stops it | The supplier list is always empty on GitHub, no data files, no notebook outputs, counts-only results, no published code pages. |
| [0005](0005-package-version-policy.md) | We keep the package versions we tested, and pause dependabot until 15 January | The pins of the tested package; security updates stay on; every version change is its own pull request. |
| [0006](0006-draft-model-setting-and-llm-changes.md) | The draft model is a setting, and every LLM change is a small pull request | `CEVA_DRAFT_MODEL`; the kind-first mode is off by default. |
| [0007](0007-a-13th-command-for-monitoring.md) | A 13th command, `ceva-monitor`, for monitoring categories and volumes | Weekly signals and flags into the dashboard's run history; it ships to CEVA. |
| [0008](0008-draft-on-a-local-vllm-server.md) | The draft can also use a local vLLM server (opt-in), and Qwen3-8B is the first model to try on it | `CEVA_DRAFT_BACKEND=vllm`, `VLLM_URL`; local only; the default stays Ollama and Ministral; not benchmarked. |
| [0009](0009-ollama-inside-the-app-container-on-the-platform.md) | The draft model runs inside the app container on the platform (Ollama, CPU, Qwen3-8B) | Same container, 127.0.0.1 only, so the privacy guard is unchanged; off unless `CEVA_OLLAMA_MODEL` is set; not run on the platform yet. |
| [0010](0010-two-draft-buttons-ministral-8b-and-14b.md) | Two draft buttons on the agent card: Ministral 3 8B and Ministral 3 14B | One button per model, drafts side by side; the server fetches both models. |
| [0011](0011-vllm-as-a-separate-service-on-the-platform.md) | The draft comes from a separate vLLM service on the platform's GPU, and one host name is allowed for it | `CEVA_VLLM_TRUSTED_HOSTS=ceva-vllm`; only for `VLLM_URL`; default unchanged; needs team and CEVA agreement before deploy; not run yet. |
| [0012](0012-qwen3-embedding-replaces-bge-m3-as-the-meaning-model.md) | Qwen3-Embedding replaces bge-m3 as the meaning model | Default `qwen3-embedding:4b`; bge-m3 still accepted; the draft benchmark stays on bge-m3; retrain and measure before reporting numbers; CEVA's OK needed. |

Each record says its own status. A record that says "Accepted when this pull request is merged" is accepted once it is on `dev`.

## Adding a record

1. Take the next free number and a short name: `0007-short-name.md`.
2. Use the same parts as the others: date, status, context, decision, alternatives we considered, consequences. Half a page is often enough.
3. Put it in the same pull request as the change it explains, or in its own pull request before that change.
4. Add a row to the table above.
