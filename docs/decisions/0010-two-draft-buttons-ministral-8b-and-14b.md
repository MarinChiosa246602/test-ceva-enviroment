# 0010 - Two draft buttons on the agent card: Ministral 3 8B and Ministral 3 14B

Date: 10 December 2026
Status: proposed. Accepted when this pull request is merged.

## Context

The team has not chosen the local draft model yet (decision 0006). On the server the agent card had one draft button and one model. Marin wants to compare Ministral 3 8B and Ministral 3 14B on the same email, so the page needs one button per model.

## Decision

1. **One button per model on the agent card** ("Write the draft with Ministral 3 8B" and "... 14B"), side by side. Each button asks its own model (`first_message(..., model=tag)`), and each draft is kept and shown under its own button, so both can be read next to each other. The draft code, the masking, the safety check and the copied form lines are the same for both.
2. **The two models are a constant** in `settings.py` (`DRAFT_BUTTON_MODELS`): the Ministral 3 8B tag (also used by the benchmark row `ministral-3-8b`) and `DEFAULT_DRAFT_MODEL`, the 14B. `CEVA_DRAFT_MODEL` still sets the model of everything else (the TOPdesk page, the speed test, the set-up check). With `CEVA_DRAFT_BACKEND=vllm` there is one button for that model, because Ollama tags mean nothing to vLLM.
3. **A button is disabled when its model is not in Ollama**, with a note and the `ollama pull` line. If neither model is there the page says which models it needs.
4. **The server fetches both models.** `CEVA_OLLAMA_MODEL` can now hold several models, separated by commas, and `docker/start.sh` fetches them one after the other (8B first). The stack file sets the two tags and no longer sets `CEVA_DRAFT_MODEL` (this replaces the Qwen3-8B choice of decision 0009).

## Alternatives we considered

- **A drop-down with one button.** Fewer buttons, but the two drafts could not be compared on the same email without pressing again and losing the first.
- **Both models for every draft automatically.** Doubles the time and the memory use for every ticket, and the draft is on click only.

## Consequences

- Only one model sits in memory (`OLLAMA_MAX_LOADED_MODELS=1`), so switching between the buttons reloads a model: the first draft after a switch is slower. On a CPU the 14B (about 9 GB of weights) is the slower one. Raising the limit to 2 would keep both loaded and needs about 16 GB or more for the models alone; do that only after the memory limit of the container is raised.
- The first start downloads about 14 GB into the `ceva-models` volume. If that volume is not writable for the container user, `docker/start.sh` says so in the container log and uses `/tmp/models` instead: the page works, but both models are fetched again after every restart. The start script also writes one line per model (`model ready` or `FAILED`) to the container log.
- The draft waits up to `CEVA_DRAFT_TIMEOUT` seconds for a model (default 180; the stack file sets 900, because a CPU draft can take minutes and the first one loads the model).
- Neither model is benchmarked for this prototype on the server; the benchmark results of decision 0006 are the only numbers we have for them, and the page still says the team has not chosen a model.
