# 0012 - Qwen3-Embedding replaces bge-m3 as the meaning model

Date: 10 December 2026
Status: proposed. Accepted when this pull request is merged. The numbers that the team and CEVA relied on were made with bge-m3, so the points under "Before it counts" apply before anyone reports numbers made with the new model.

## Context

The meaning model of the field helper is an embedding model: it turns the subject and body of an email into numbers, and a logistic regression learned on those numbers votes together with the words model and the rules. It has been bge-m3 since 8 November, and `ceva-train` refused every other embedding model. Marin decided to use the Qwen model instead of bge-m3. The Qwen model that does this job is Qwen3-Embedding (Alibaba, Apache 2.0), not the chat model Qwen3-8B, which writes text and gives no vectors.

What is the same for every embedding model in the helper: the text that is embedded (subject, a line break, the body cut at 2,000 characters), no prefix, a window of 2,048 tokens. The page embeds a ticket with the model named inside the trained file (`field_model.joblib`), with the same text and window as the training, so each trained file keeps using the model it was trained with.

## Decision

1. **The default meaning model is `qwen3-embedding:4b`** (`settings.QWEN3_EMBED_MODEL`, 2,560 numbers per email, about 2.5 GB in Ollama). `CEVA_EMBED_MODEL` still sets it; an empty value means the default. The other sizes are accepted: `:0.6b` (1,024 numbers, about 0.6 GB, the closest to bge-m3 in size) and `:8b` (4,096 numbers, about 4.7 GB).
2. **`ceva-train` accepts Qwen3-Embedding and bge-m3, and nothing else** (`settings.embed_model_ok()`): any `qwen3-embedding` tag, an `hf.co/Qwen/Qwen3-Embedding-*` file, and `bge-m3` (or `bge-m3:latest`). bge-m3 stays accepted so the old model can be trained again for a comparison or to go back: `CEVA_EMBED_MODEL=bge-m3`. A name like `qwen3-embedding-evil` is refused.
3. **The draft benchmark keeps bge-m3.** Its "close in meaning" scores and their bars were set with bge-m3, so `research/benchmark_messages/run_benchmark.py` is pinned to `settings.BENCHMARK_EMBED_MODEL` (bge-m3), and no longer follows `CEVA_EMBED_MODEL`. Changing that is a decision of its own, with a new baseline.
4. **`ceva-check-setup` and the speed test name the meaning model that is set**, not always bge-m3. `research/embed_vs_words.py` takes the new default too (`--model bge-m3` runs the old one).

## Before it counts

- **The trained file has to be made again.** A `field_model.joblib` trained with bge-m3 keeps working, but it asks Ollama for bge-m3 (so bge-m3 must stay pulled until the new file exists). The new model only takes effect after `ceva-train` with it: about 20 minutes for the vectors of 38,377 emails with bge-m3 on a graphics card (not measured for Qwen; the cache file is per model, `embeddings_qwen3_embedding_4b_c.npz`, so the bge-m3 cache stays).
- **Not measured.** The field scores of the project (8 to 27 November) are bge-m3's. Qwen3-Embedding has not been run on CEVA's tickets, on this machine (no Ollama here) or on the server. Score it on the same test tickets (`research/embed_vs_words.py --model qwen3-embedding:4b --with-our-words --ensemble`, and the scores that `ceva-train` prints), as counts only, and put them next to bge-m3's in the pull request that trains the new file. If it is worse, go back with `CEVA_EMBED_MODEL=bge-m3` and retrain.
- **CEVA's written OK.** Qwen3-Embedding is a new model that will see real ticket text, and decision 0006 point 4 asks for CEVA's written OK for each such model. It is not documented in this repository: please attach it to the pull request. It runs in Ollama on this machine like bge-m3, so the privacy guard is unchanged.

## Alternatives we considered

- **Keep bge-m3 and add Qwen3-Embedding as an option.** The safer way (decision 0006 point 3 asks for numbers before a new default), and the first version of this decision, but Marin asked for a replacement.
- **Use the chat model Qwen3-8B to pick the fields.** A different method (no training, much slower, no calibrated 97% line); it would need its own decision and benchmark.
- **Qwen3-Embedding 0.6B or 8B as the default.** The 0.6B is the closest to bge-m3 in size and speed, the 8B is the strongest and the biggest. We took the 4B in the middle; the setting makes any of them a one-line change, and the measurement decides.

## Consequences

- **Bigger vectors, bigger files.** 2,560 numbers instead of 1,024: the vector cache grows by about 2.5 times (it was about 4 KB per email), and the trained file grows too. The 8B would be 4,096 numbers.
- **Qwen3-Embedding is built to take an instruction in front of a search query.** The helper embeds every email the same way, with no prefix, which is the normal use for features of a classifier. A prefix might do better; that is for the measurement, not for the helper.
- **The server:** the meaning model is still off there (rules and words model only): there is no embedding server and no trained file in the volume. It can be switched on later with `CEVA_OLLAMA_MODEL=qwen3-embedding:0.6b` (or `:4b`; the start script runs Ollama in the app container for it) and the new trained file in the data volume, after the measurement.
- **Documents.** The statements about how the helper works now name Qwen3-Embedding; the measured results (accuracy, time, memory, the sizes of bge-m3) are left as they were measured and say bge-m3.
