# 0011 - The drafts come from two separate vLLM services on the platform's GPUs (Ministral 3 8B and 14B), and their host names are allowed

Date: 10 December 2026
Status: proposed. Accepted when this pull request is merged, and not deployed before the team has agreed and CEVA has been told (point 6).

## Context

Decisions 0009 and 0010 run Ollama inside the app container, on the CPU, because the pod has no graphics card (checked on 10 December: no `/dev/nvidia*`, no `nvidia-smi`). The drafts are slow there. The platform owner has now told us to run vLLM as a separate service of the stack on a GPU: the platform picks a GPU server for it and gives it a slice of a card (`BUAS_GPU_MEMORY`). Our helper already has a vLLM backend (decision 0008). Marin wants both draft buttons of decision 0010, Ministral 3 8B and Ministral 3 14B, on vLLM. A vLLM process serves one model, so each button gets its own service.

One thing stops this: on the platform every service is its own container, so a model server can never be on 127.0.0.1, and our guard (`local_ollama_only()`, decisions 0004, 0006 and 0008) refuses every other address. The platform owner pointed at exactly this, and decision 0009 says the team and CEVA agree before the guard is loosened.

## Decision

1. **The stack gets two more services**, `ceva-vllm-8b` (`mistralai/Ministral-3-8B-Instruct-2512`) and `ceva-vllm-14b` (`mistralai/Ministral-3-14B-Instruct-2512`), both `vllm/vllm-openai:v0.34.0` with `--max-model-len 8192`, `--gpu-memory-utilization 0.9` and the Mistral loading flags of the model card (`--tokenizer-mode mistral --config-format mistral --load-format mistral`). Neither has a published port. The models are stored in one new volume, `ceva-hf-cache`. The GPU slices (`BUAS_GPU_MEMORY`) are 16 GB and 24 GB: estimates (the weights are FP8, about 9 GB and 16 GB, plus the context) that the platform owner must confirm.
2. **`ceva-app` uses them** through `CEVA_DRAFT_BACKEND=vllm` and a new setting, `CEVA_VLLM_SERVERS`: model@address pairs, one per draft button (`mistralai/Ministral-3-8B-Instruct-2512@http://ceva-vllm-8b:8000,...`). Without it the backend keeps the one server of `VLLM_URL` (decision 0008). `CEVA_DRAFT_MODEL` (the 14B) is the model of everything outside the buttons, such as the TOPdesk page. `CEVA_OLLAMA_MODEL` is removed from the stack file, and so are the 16 GB limit and the `ceva-models` volume that only the Ollama models needed.
3. **The agent card shows one button per server**, labelled "Ministral 3 8B" and "Ministral 3 14B", each asking its own server. A button is off until its server serves its model, and a server that is not up switches only its own button off. The sentence "only one model sits in memory at a time" is shown for Ollama only.
4. **Host names are allowed, and nothing else changes.** A setting, `CEVA_VLLM_TRUSTED_HOSTS` (empty by default), lists the service names that a vLLM address may use besides this laptop. Every part of the guard follows it, for every address of `CEVA_VLLM_SERVERS`: `local_ollama_only()`, `draft_server_problem()` (the TOPdesk page and the agent card), `ceva-check-setup` and `ceva-measure-speed`. Rules:
   - It only applies to the vLLM addresses, never to `OLLAMA_URL`: the meaning model still talks to an Ollama on this machine only.
   - Only a plain service name is accepted: letters, digits and hyphens, no dot (so no internet name) and not an address in any form (decimal, octal or hex). Anything else stops the start with a clear message.
   - One address that is not allowed stops the draft for all buttons.
   - The no-proxy opener is still installed, so a proxy of the platform never gets the email text.
   - The default is empty, so a laptop behaves exactly as before.
5. **The thinking switch is for Qwen3 only.** The vLLM request used to carry `chat_template_kwargs: enable_thinking=false` for every model. Only Qwen3 thinks; the Mistral loading mode may not take the extra setting. The Ministral 3 models never think, so they get the plain request.
6. **Before this is deployed.** Our rule is that models run locally and the email text stays on our own servers (decisions 0004 and 0006). The vLLM services are other containers, on GPU servers that the platform picks, and the text travels to them over the stack's own network. The platform owner says this stays inside the platform's servers (BUas), and the services have no published port, but we have not checked where the platform puts those GPU servers. The team and CEVA must agree to this before the stack file is deployed. The agreement is not documented in this repository: please attach it to the pull request. CEVA's written OK for a draft model (decision 0006 point 4) was given for the Ministral models in Ollama; here the same two models run as Mistral AI's own weights, not the 4-bit GGUF files, so check that the OK names them too.
7. **A change of serving is not a change of the team's choice.** The models are not benchmarked on vLLM (decision 0006 point 3); the page still says the team has not chosen a model.

## Alternatives we considered

- **Leave the guard alone and keep Ollama in the app container.** Safe, but the drafts stay slow on a CPU, and the pod has no GPU.
- **One vLLM service with Qwen3-8B-AWQ** (the platform owner's example). Smaller, one slice, but it is not the pair of models Marin compares.
- **Allow any address in the stack's private network.** Simpler, but it would let the address point at any service, so we allow exactly the names in the list.
- **Trust the setting for Ollama too.** Not needed: the meaning model stays inside the app container.

## Consequences

- **Not run yet.** We have not started the two services. vLLM's version, the Mistral loading flags, JSON-schema answers with the Mistral tokenizer mode and the slice sizes are untested. The first start downloads about 25 GB, so the buttons stay off for a while. Check the service logs in Portainer and `nvidia-smi` in each service.
- **The draft differs from Ollama's.** These are Mistral's FP8 weights, not the 4-bit GGUF files of decision 0010, so the same email may give a different draft; nothing is measured.
- **The image tag in `docker-compose.yml` must be replaced** by the commit hash of the Build Image run after the merge: the old tag does not have this code.
- **The stack file and the settings must agree**, and a test checks it: the services named in `CEVA_VLLM_SERVERS` exist, run the same model, have no published port and are the only trusted names.
- **The EANs are shown** on the agent card, in the draft and in the email text, because the agent copies the draft to the colleague, who needs them. `CEVA_HIDE_EANS=1` hides every 13-digit number again (for a screenshot).
- **The Ollama in the image stays**, switched off, for a stack without the GPU services and for laptops. It can be removed in a later decision when nobody uses it.
