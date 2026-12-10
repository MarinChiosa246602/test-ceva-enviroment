# 0006 - The draft model is a setting, and every LLM change is a small pull request

Date: 27 November 2026
Status: proposed. Accepted when this pull request is merged.

## Context

The draft message to the warehouse colleague is still a prototype. The model name is written twice in the code: as `MODEL` in `draft.py` and as `DRAFT_MODEL` in the set-up check. Our environment document tells the reader to change both, which is easy to get wrong.

We also keep testing other local models and prompt ideas: other Ministral 3 sizes, and a "kind first" mode in which the model first picks the kind of question. On 26 November the kind-first mode missed the first bar of the draft benchmark by 3 tickets, on the same 200 test tickets as on 9 November. The team has not agreed on those results yet.

## Decision

1. **One setting.** Pull request 2 adds `CEVA_DRAFT_MODEL` to `src/ceva_helper/core/settings.py`. Its default is the Qwen3-4B-Instruct-2507 (Q4_K_M) tag we use today, so nothing changes when the variable is not set. `draft.py` and `ceva-check-setup` both read it from there. Nothing else holds the model name.
2. **The kind-first mode comes in switched off.** Pull request 2 brings the kind-first code into `draft.py`, off by default, so the helper writes the same drafts as now. The benchmark scripts in `research/benchmark_messages/` can switch it on.
3. **Every later LLM change is its own small pull request**: a new default model, a prompt change, or switching the kind-first mode on. Each one says, in its description:
   - what changed, in one sentence;
   - the benchmark result on the same 200 test tickets, as counts only, next to the current default;
   - which of the four bars it meets;
   - that the team agreed.
4. Before a new model sees real ticket text, CEVA's written OK for that model is on file. Models run locally only, through Ollama on 127.0.0.1.

## Alternatives we considered

- **Keep two constants in the code.** It works, but every model test means a code edit and a new fingerprint.
- **A list of allowed models in the settings.** Stricter, but every new candidate would need a code change before it can even be tested.
- **Collect LLM changes in one big pull request.** Then a reviewer cannot tell which change moved which number.

## Consequences

- Testing another model is `$env:CEVA_DRAFT_MODEL = "<tag>"`, with no code edit.
- The code fingerprint changes once in pull request 2, and not again for each model test.
- A changed default model is visible in the code and in the set-up check, so it needs a pull request and a review.

## Update: the default is now Ministral 3 14B

The default of `CEVA_DRAFT_MODEL` changed from Qwen3-4B-Instruct-2507 to `hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M` (a request from Marin). On the same 200 test tickets (26 and 27 Nov, university workspace, draft step version 1) the 14B asks the right question on 57.0%, against 36.5% for Qwen3-4B on 9 Nov, but only 79.5% of its drafts pass the safety check (Qwen3-4B: 90.5%). The safety check in the helper is unchanged, so an unsafe draft is still refused, but more drafts will be refused than with Qwen. The safety fix (version 2: 95.5% safe) is not in the helper yet. No model reaches the 65% bar. The 14B is about 9 GB: check it fits the laptop. The old tag stays in `settings.py` as `QWEN_DRAFT_MODEL`, so the benchmark rows `qwen3-4b` and `qwen3-4b-kind` still run the Qwen model; `ministral-3-14b` is a new benchmark row.

## Update: a vLLM backend

Point 4 ("through Ollama on 127.0.0.1") is extended, not replaced, by [decision 0008](0008-draft-on-a-local-vllm-server.md): the draft can also run on a local vLLM server on 127.0.0.1, switched on with `CEVA_DRAFT_BACKEND=vllm`. The default is unchanged, and points 1 to 3 apply to it in full.
