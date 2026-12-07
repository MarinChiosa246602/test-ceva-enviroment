# Which model writes the draft message best? Comparison of all models tested (28 Nov 2026)

One page with every model we ran on the draft-message benchmark: Qwen3-4B (our current model), the three
Ministral 3 sizes (3B, 8B, 14B) and four bigger models (Qwen3-14B, Mistral Small 24B, Qwen3-32B, Llama 3.3 70B).
Counts only: no ticket text, call numbers, EANs or names.

## 1. The test (the same for every model)

| What | Value |
|---|---|
| Tickets | 200 real test tickets, seeded random sample (seed 42) of the test split of folder 11 (2,802 tickets) |
| Prompt | the masked bol email, the agent's saved subcategory, the 3 closest real agent messages of the same subcategory as examples |
| Settings | temperature 0, seed 42, num_ctx 8192, num_predict 300, thinking off, Q4_K_M for every model |
| Answer key | the first message the agent really sent to the warehouse |
| Human line | 1,000 of 4,624 pairs of two real agent messages (same request type and site) |
| Judge | llama3.1:8b, 1 to 5, on 100 tickets; indicative only |
| Where | the university workspace (`ws-246602`), 26 to 27 Nov 2026 |
| Same exam? | yes: the rules draft and the typical agent ask give exactly the 9 Nov numbers in every run |

**Draft step version 1** is the 9 Nov helper. **Version 2** (`+fix`) names every forbidden word in the prompt and
gives a draft that fails the safety check one second try. A draft that still fails is replaced by the rules draft,
so the agent always gets a safe draft.

## 2. The bars (team decision rule of 8 Nov 2026)

A model passes only when all four hold, against the rules draft of the same run:

| Bar | Needed |
|---|---|
| 1. Right question (same kind of ask as the agent, of all tickets) | at least 65.0% (rules 55.0% + 10) |
| 2. At human level | at least 32.5% (the rules draft) |
| 3. Invented values that reach the agent | 0 |
| 4. Safe drafts | at least 85% |

## 3. All models, one table

The 95% margin on a share near 50% with 200 tickets is about **7 points**: a smaller gap can be noise.

| Model | Download | Version | Safe % | Right question % | At human level % | Invented | Judge | Seconds per draft, median (p95) | Bars |
|---|---|---|---|---|---|---|---|---|---|
| rules draft (reference) | - | - | 100 | 55.0 | 32.5 | 0 | 2.43 | 0.0 | reference |
| typical agent ask (reference) | - | - | 100 | **62.0** | **59.0** | 0 | 2.54 | 0.0 | reference |
| ministral-3-3b | about 2 GB | 1 | 87.0 | 29.0 | 22.0 | 0 | 3.67 | 3.3 (5.6) | fails: right question, human level |
| qwen3-4b (current) | about 2.5 GB | 1 | 89.0 | 39.0 | 46.5 | 0 | 3.31 | 3.0 (5.2) | fails: right question |
| qwen3-4b (current) | about 2.5 GB | **2** | **97.0** | 38.5 | 47.0 | 0 | 3.15 | 3.0 (6.6) | fails: right question |
| ministral-3-8b | about 5 GB | 1 | 78.5 | 50.5 | 38.5 | 0 | 3.47 | 5.0 (8.7) | fails: right question, safety |
| ministral-3-14b | about 8 GB | 1 | 79.5 | **57.0** | 45.0 | 0 | 3.45 | 8.6 (15.3) | fails: right question, safety |
| **ministral-3-14b** | about 8 GB | **2** | **95.5** | **53.5** | 47.0 | 0 | **3.65** | 7.8 (17.6) | fails: right question |
| qwen3-14b | 9.3 GB | 2 | 92.0 | 41.0 | 45.0 | 0 | 3.51 | 8.4 (18.4) | fails: right question |
| mistral-small-24b | 15 GB | 2 | 87.5 | 47.0 | 45.5 | 0 | 3.12 | 11.35 (26.4) | fails: right question |
| qwen3-32b | 20 GB | 2 | **97.5** | 46.0 | **56.0** | 0 | 3.42 | 17.3 (38.5) | fails: right question |
| llama3.3-70b | 43 GB | 2 | **99.5** | 50.5 | 31.0 | 0 | 3.62 | 34.4 (58.0) | fails: right question, human level |

Download sizes of the four bigger models are from ollama.com; the others are approximate.

## 4. Measure by measure

- **Right question (the main job).** The best is Ministral 3 14B: 57.0% with version 1 and 53.5% with version 2.
  Qwen3-4B asks the right question on 38.5%, **15 points less** (above the margin). Bigger models do not do better
  than the 14B: Llama 70B 50.5%, Mistral Small 47.0%, Qwen3-32B 46.0%. **No model reaches the 65% bar**, and
  neither do the agents themselves (typical agent ask 62.0%).
- **Sounds like an agent (at human level).** Qwen3-32B is best (56.0%, close to the agents' 59.0%), 9 points above
  Qwen3-4B and the 14B (47.0% both). Llama 70B (31.0%) and the 3B (22.0%) write least like the agents and are
  below the rules draft.
- **Safety.** Version 2 fixes the safety bar: Qwen3-4B 89.0% -> 97.0%, the 14B 79.5% -> 95.5%. With version 1,
  the 8B and the 14B fail it. Every model with version 2 passes it.
- **Invented values.** 0 reach the agent for every model; the safety check caught each one that was written.
- **Judge.** The 14B with version 2 scores highest (3.65), Qwen3-4B lowest of the version 2 models (3.15). All
  models score above the agents' own messages (3.11), so read this column as a direction only.
- **Speed (workspace).** Qwen3-4B 3.0 s, the 14B 7.8 s, Qwen3-32B 17.3 s, Llama 70B 34.4 s per draft. On the
  team's 8 GB laptops only Qwen3-4B fits fully on the GPU.

## 5. Which model is best?

| Where the helper runs | Best model | Why |
|---|---|---|
| Our 8 GB laptops (as now) | **Qwen3-4B, version 2** | fits the GPU, 3 s per draft, 97% safe; it asks the right question less often |
| CEVA's own servers | **Ministral 3 14B, version 2** | asks the right question most often of all models (53.5%), as safe as Qwen (95.5%), best judge score, fastest of the strong models |
| CEVA's servers, if sounding like the agents matters most | Qwen3-32B, version 2 | at human level 56.0%, 97.5% safe, but about 17 s per draft and weaker on the right question |

Not recommended: Ministral 3 3B (weakest everywhere), Ministral 3 8B (between Qwen3-4B and the 14B, never
best), Qwen3-14B and Mistral Small 24B (bigger and slower than the 14B, worse on the right question), Llama 3.3 70B
(slowest, fails the human level bar).

## 6. Is the difference real?

- The 14B vs Qwen3-4B on the right question is 15 points, twice the 7-point margin: real.
- The 14B vs the bigger models on the right question is 3 to 7.5 points: within or at the margin, so "bigger is
  not better" means "not clearly better", not "worse".
- Qwen3-32B vs the others on human level: 9 points, above the margin.
- Same exam every time: identical tickets, examples, settings and reference numbers; reruns of Qwen3-4B and the
  8B land within 4 points of their 9 Nov results.

## 7. Limits

- **The right question is measured with keyword rules** on the agent's message and the draft. The agents' own
  text scores only 62% on it, so the ruler itself may be the reason no model passes. A hand check of the ruler on
  about 30 tickets is the next step, before testing even bigger models.
- **Upper bound:** every model got the agent's saved subcategory; in the helper it can be empty or wrong.
- **One sample of 200 tickets.** A 500-ticket run would bring the margin to about 4.4 points.
- **Speed was measured on the workspace,** not on a laptop or CEVA's servers.
- **The judge** is a small local model and not yet compared with agent ratings.

## 8. Short answers

- **Which model is better?** Ministral 3 14B with version 2: it asks the right question most often and is as safe
  as Qwen3-4B. Qwen3-4B is faster and the only one that fits our laptops.
- **Does a bigger model help?** Not past about 14B: models from 24B to 70B are slower and not better at the right
  question.
- **Does any model pass?** No. Every model fails the right-question bar (65%); so would the agents' own text (62%).
- **What would change the choice?** A hand check showing the keyword ruler undercounts the 14B (or a fairer bar),
  the helper moving to CEVA's servers, or a laptop speed test of the 14B.

## 9. Two lines for CEVA (draft)

Of all models we tested (3B to 70B), **Ministral 3 14B** asks the warehouse the right question most often (53.5%
against 38.5% for our current Qwen3-4B) and, with our improved draft step, is as safe (95.5% safe drafts); bigger
models did not do better. None passes our bars yet, so we keep Qwen3-4B on the laptop and would move to the 14B if
the helper runs on CEVA's own servers.

## Sources

- [results_real_2026-11-09.md](results_real_2026-11-09.md): the 9 Nov run (laptop).
- `results_real_2026-11-26-examples-full.md`: version 1, Qwen3-4B and the three Ministral sizes (workspace).
- [results_real_2026-11-27-fix.md](results_real_2026-11-27-fix.md): version 2, Qwen3-4B and the 14B.
- `results_real_2026-11-27-bigger.md` (the server file `results_real_2026-11-27.md`): version 2, the four bigger models.
