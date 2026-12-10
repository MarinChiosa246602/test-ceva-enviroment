# 0009 - The draft model runs inside the app container on the platform (Ollama, CPU, Qwen3-8B)

Date: 10 December 2026
Status: proposed. Accepted when this pull request is merged.

## Context

On the server the page shows "Start Ollama (the local AI model) to write the draft", because the image holds code only and the platform has no model server (the stack file said so, and said to ask the platform owner before changing it). Marin needs the draft on the server. Marin confirmed that the platform owner agrees and that CEVA's written OK for a draft model is in place (decision 0006 point 4). Neither is documented in this repository: please attach them to the pull request.

What we measured in the running pod (10 December): no memory limit and no CPU limit are set (the host shows about 1.5 TB of memory and 256 cores), there is no graphics card (`/dev/nvidia*` does not exist), and the pod can reach huggingface.co, ghcr.io and registry.ollama.ai.

The helper only talks to a model server on 127.0.0.1, localhost or ::1, so the ticket text can never leave the machine (decision 0004 and `local_ollama_only()`). The pod is named like a Portainer stack on Kubernetes, where every service of a stack usually becomes its own pod. A second service called `ollama` would then not be on localhost, and the guard would refuse it.

## Decision

1. **Ollama runs in the same container as the page**, on 127.0.0.1:11434. The privacy guard is not changed and not weakened: the ticket text goes from the page to a process in the same container, nothing else.
2. **The image gets Ollama, CPU only.** The `Dockerfile` has a first stage that downloads one pinned release (v0.40.21) and checks its sha256, cuts out the CUDA and ROCm libraries, and copies the rest into the final image. The image is still code plus the Ollama program: no model, no data.
3. **It is off unless asked for.** `docker/start.sh` is the start command. It starts `ollama serve` and fetches the model in the background only when `CEVA_OLLAMA_MODEL` is set, then starts the page. Without that variable the image behaves as before.
4. **The model is Qwen3-8B, 4-bit** (`hf.co/Qwen/Qwen3-8B-GGUF:Q4_K_M`, about 5 GB), set in `docker-compose.yml` as `CEVA_OLLAMA_MODEL` and `CEVA_DRAFT_MODEL`. It is stored in a new volume, `ceva-models`, so it is fetched once. The code of the helper does not change: this is the existing Ollama backend of decision 0006.
5. **Settings of the server**: `OLLAMA_NO_CLOUD=1` (no cloud features), one request at a time, one model in memory, kept for an hour. A memory limit of 16 GB for the container, and no CPU limit on purpose (the model server counts the cores it sees, so a lower quota would make it slower).
6. **The default model of the code stays Ministral 3 14B.** The server sets its own through the environment. Qwen3-8B is still not benchmarked: decision 0006 point 3 (counts on the 200 test tickets) applies before anyone calls it the team's model, and the page still says "Ministral 3 14B is used for testing only".

## Alternatives we considered

- **A separate `ollama` service and an exception in the guard** for that one host name. Simpler to run, but it loosens the client-data rule, and the team and CEVA would have to agree to it first.
- **vLLM** (decision 0008). It needs a graphics card, and the pod has none.
- **Keep the draft off on the server** and use it on laptops only. It stays possible: remove the two variables.

## Consequences

- **Not run yet.** The Dockerfile, the start script and the stack file have not been run on the platform. The first start pulls a bigger image (Ollama without the graphics libraries; we have not measured by how much) and then about 5 GB of model, so expect a slow first start and a "Start the local AI model" message until it is done. Progress: `cat /tmp/ollama-pull.log` in the container.
- **Speed is unknown.** On a CPU a draft of at most 300 tokens may take from several seconds to a minute or more. The first draft after a restart also loads the model. If it is too slow, tune the threads and look at a smaller model, but only after measuring.
- **The meaning model (bge-m3) is not added**: the server keeps running on the rules alone for the fields.
- **The stack file must not be deployed with the old image tag**: the start command does not exist there. After the merge, the Build Image workflow makes the new image (it now also runs when `docker/` changes), and the tag in `docker-compose.yml` is replaced by that commit hash, as before.
- **The volume must be writable by user 10001** (`ceva`). A new named volume is, because the image creates `/models` for that user. On Kubernetes a persistent volume may need `fsGroup`: if the pull log says "permission denied", that is why.
- **The container grows**, and its restarts are slower while the model loads from the volume.

## Update: the models

The model of point 4 (Qwen3-8B) is replaced by Ministral 3 8B and 14B, one draft button each: see [decision 0010](0010-two-draft-buttons-ministral-8b-and-14b.md). Everything else of this decision stands.

On the platform the draft now comes from a separate vLLM service on a GPU: see [decision 0011](0011-vllm-as-a-separate-service-on-the-platform.md). The Ollama of this decision stays in the image for a stack without that service; it is off unless `CEVA_OLLAMA_MODEL` is set.
