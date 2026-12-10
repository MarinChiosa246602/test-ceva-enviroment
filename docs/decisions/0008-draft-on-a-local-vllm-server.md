# 0008 - The draft can also use a local vLLM server (opt-in), and Qwen3-8B is the first model to try on it

Date: 10 December 2026
Status: proposed. Accepted when this pull request is merged.

## Context

Marin asked to try Qwen3-8B for the draft message to the warehouse colleague, with the serving recipe on <https://recipes.vllm.ai/Qwen/Qwen3-8B>. The draft only knew Ollama (`/api/chat`), and decision 0006 point 4 says models run "locally only, through Ollama on 127.0.0.1". vLLM is another server with another API (OpenAI style, `/v1/chat/completions`), so it needs code, not only a setting.

What we found about the recipe and the laptop:

- The commands on the recipe page are for 8x Ascend 910B and for Xeon 6 CPUs. It gives no NVIDIA settings and no memory figures, and it does not say how to switch thinking off.
- `Qwen/Qwen3-8B` in BF16 is about 16 GB. The team laptop we checked has an RTX 4060 with 8 GB, so only a 4-bit build can fit: `Qwen/Qwen3-8B-AWQ` (about 6 GB). vLLM has no native Windows build, so it runs in Docker Desktop (WSL2) with the NVIDIA runtime.
- Qwen3 is a hybrid thinking model. With thinking on, the 300-token limit of the draft would be spent on thinking and every draft would come back "cut off". Thinking is therefore switched off in every request.
- The cheapest way to try Qwen3-8B needs no code: `$env:CEVA_DRAFT_MODEL = "hf.co/Qwen/Qwen3-8B-GGUF:Q4_K_M"` in Ollama (a 4-bit GGUF of about 5 GB, Apache 2.0).

## Decision

1. **A second backend, off by default.** `CEVA_DRAFT_BACKEND` is `ollama` (default) or `vllm`. With `vllm`, `draft.py` sends the same prompt to `VLLM_URL` (default `http://127.0.0.1:8000`) and `CEVA_DRAFT_MODEL` is a model id of that server (default `Qwen/Qwen3-8B`; `Qwen/Qwen3-8B-AWQ` for an 8 GB card). The masking of values, the examples, the safety check and the form lines the agent copies are the same code for both backends. Only the transport differs.
2. **The request to vLLM**: thinking off with `chat_template_kwargs: {"enable_thinking": false}`; the JSON shape forced with `response_format` (`json_schema`); `temperature` 0, `seed` 42, `max_tokens` 300 (Ollama's `num_predict`). Ollama's `num_ctx` is the server's `--max-model-len` there, and `num_gpu` has no twin. A `<think>` block, if the server still returns one, is cut out of the answer. `finish_reason` and `usage` are mapped to the counts the benchmark already reads (`done_reason`, `eval_count`, `prompt_eval_count`), so "cut off" is still counted.
3. **The email text still never leaves the laptop.** This extends decision 0006 point 4: models run locally only, through Ollama on 127.0.0.1 or, when this backend is chosen, through vLLM on 127.0.0.1. `local_ollama_only()` also stops when `VLLM_URL` is another computer (and installs the no-proxy opener), `ceva-check-setup`, `ceva-measure-speed` and the TOPdesk page check the same address, and the benchmark calls the same guard. The vLLM container must be published on 127.0.0.1 only (see the command below). The meaning model (bge-m3) stays in Ollama, so with this backend two servers run.
4. **The default does not change.** `DEFAULT_DRAFT_MODEL` stays Ministral 3 14B in Ollama. Qwen3-8B has not been benchmarked. Making it (or this backend) the default is its own small pull request, as decision 0006 point 3 says: counts on the same 200 test tickets next to the current default, which of the four bars it meets, and that the team agreed. Decision 0006 point 4 also stays: CEVA's written OK for a model before it sees real ticket text.
5. **Benchmark rows**: `qwen3-8b` (Ollama, `hf.co/Qwen/Qwen3-8B-GGUF:Q4_K_M`), `qwen3-8b-vllm` (`Qwen/Qwen3-8B`) and `qwen3-8b-awq-vllm` (`Qwen/Qwen3-8B-AWQ`). The two `-vllm` rows only run with `CEVA_DRAFT_BACKEND=vllm`. The results file records `draft_backend`, because the GGUF 4-bit and the AWQ 4-bit are different quantisations and their numbers are not the same measurement.
6. **`docker-compose.yml` is not changed.** The platform has no model server and the platform owner has to agree before that changes.

### Starting vLLM on a laptop with an 8 GB card (not yet run by us)

```powershell
docker run --rm --gpus all --ipc=host -p 127.0.0.1:8000:8000 `
  -v "$env:USERPROFILE\.cache\huggingface:/root/.cache/huggingface" `
  vllm/vllm-openai:latest Qwen/Qwen3-8B-AWQ `
  --max-model-len 4096 --gpu-memory-utilization 0.90 --enforce-eager
$env:CEVA_DRAFT_BACKEND = "vllm"
$env:CEVA_DRAFT_MODEL = "Qwen/Qwen3-8B-AWQ"   # the id the server serves
uv run ceva-check-setup                        # shows "vLLM draft model : yes" when it is up
```

On a bigger card, serve `Qwen/Qwen3-8B` as the recipe does (`vllm serve Qwen/Qwen3-8B`) and leave `CEVA_DRAFT_MODEL` unset. We do not pass `--reasoning-parser`: thinking is off per request, and a reasoning parser can move the answer out of `content`.

## Alternatives we considered

- **Only the Ollama tag.** No new code and the quickest test, and it still works. We added the backend because the recipe and the server route were asked for, and because vLLM is the usual way to serve a model on a platform later.
- **Replace Ollama with vLLM.** No: bge-m3 for the meaning model and every benchmark so far run in Ollama.
- **A change of the default in the same pull request.** No: nothing is measured yet (decision 0006 point 3).
- **Letting `OLLAMA_URL` point at vLLM.** No: the two APIs differ, and the guard and the set-up check would have to guess which one they talk to.

## Consequences

- With the settings unset nothing changes: the Ollama request is byte for byte the one of decision 0006 (the tests that pin it still pass).
- The code fingerprint of `ceva-check-setup` changes once, with this pull request. `ceva-check-setup` now also prints `draft backend`.
- With `CEVA_DRAFT_BACKEND=vllm` and a `VLLM_URL` that is not this laptop, the shared guard `local_ollama_only()` also stops `ceva-train` and `ceva-monitor` and switches off the meaning model on the agent card, although they only talk to Ollama. That is the safe way to fail, and we keep it simple: fix the address and they work again.
- This is tested with a made-up vLLM only (the request, the answer, the guard, the set-up check). It has not been run against a real vLLM server yet, and the 8 GB command above is a first try, not a tested recipe: the context length or `--gpu-memory-utilization` may need a change.
- Two things to watch on a small card: vLLM stops with a "free memory" error at start-up when other programs hold GPU memory (close them, or lower `--gpu-memory-utilization`), and unlike Ollama it does not cut a prompt that is too long for `--max-model-len`: it answers HTTP 400, which the helper shows as "the model did not answer (400)". Our prompt (system text, up to 3 examples, an email cut at 1,500 characters) is estimated at 2.5 to 3.5 thousand tokens, not measured.
- Until the benchmark has run, we make no claim about how good the Qwen3-8B drafts are.
