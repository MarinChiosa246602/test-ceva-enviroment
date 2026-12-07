> **Note added 27 Nov 2026 (by hand).** The 9 Nov exam (full file, same 200 tickets, 3 examples, human line on 1,000 pairs) with draft step version 2 (`+fix`: every forbidden word named in the prompt, one second try for a failed draft). Version 1 rows of the same exam: results_real_2026-11-26-examples-full.md. Ran on the university workspace (the "on this laptop" line is fixed script text).

# Message benchmark: real set, 2026-11-27-fix (UPPER BOUND: the agent's saved Subcategory was given to every contestant)

Tickets: 200; a seeded random sample of the test split (not stratified by subcategory) (reference ask recognised on 159; other: 20.5%). Subcategory: the agent's saved Subcategory (upper bound: the helper's proposal can be empty). Examples: draft._examples(): the 3 closest real learn messages of the same subcategory. Embedding: bge-m3. Text unit: the written ask only, markers replaced by kind words, both sides.

Human-pair line (ceiling): median 0.69 (Q1 0.614, Q3 0.794) on 1000 of 4624 pairs: two real agent messages, same request type and site, next to each other in time (non-overlapping). Unrelated-pair line (floor): median 0.53 (Q1 0.491, Q3 0.577) on 1000 pairs from 159 references with a recognised ask; 30 floor pairs above the ceiling median.

## Main table (system view: a failed model draft is replaced by the rules draft; same N for every row)

| Contestant | N | Safe % (n) | Right ask of all % | Right ask of labelled % (n) | Values kept % mean (median) | Invented drafts | Cosine median | Rescaled median | At human level % (n) | Judge mean (4 or 5 %) (n) | Seconds median (p95) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rules | 200 | 100.0 (200) | 55.0 | 69.2 (159) | 83.9 (100.0) | 0 | 0.629 | 0.619 | 32.5 (200) | 2.44 (17.0) (100) | 0.0 (0.0) |
| typical | 200 | 100.0 (200) | 62.0 | 78.0 (159) | 80.6 (100.0) | 0 | 0.73 | 1.247 | 59.0 (200) | 2.55 (24.0) (100) | 0.0 (0.04) |
| qwen3-4b+fix | 200 | 97.0 (194) | 38.5 | 48.4 (159) | 83.3 (100.0) | 0 | 0.683 | 0.96 | 47.0 (200) | 3.15 (50.0) (100) | 3.0 (6.6) |
| ministral-3-14b+fix | 200 | 95.5 (191) | 53.5 | 67.3 (159) | 84.0 (100.0) | 0 | 0.685 | 0.966 | 47.0 (200) | 3.65 (67.0) (100) | 7.8 (17.6) |

## Model view (safe drafts only)

| Contestant | n safe | Right ask of labelled % (n) | Values kept % mean | Rescaled median | At human level % (n) | Judge mean (n) | Extra asks % | Words diff median | Over 3 sentences or 60 words % | Problem kinds |
|---|---|---|---|---|---|---|---|---|---|---|
| rules | 200 | 69.2 (159) | 83.9 | 0.619 | 32.5 (200) | 2.44 (100) | 31.0 | -7.0 | 0.0 | {} |
| typical | 200 | 78.0 (159) | 80.6 | 1.247 | 59.0 (200) | 2.55 (100) | 22.0 | -2.0 | 0.0 | {} |
| qwen3-4b+fix | 194 | 48.4 (155) | 83.6 | 0.978 | 47.9 (194) | 3.15 (97) | 45.4 | -3.0 | 0.0 | {'word not allowed': 6} |
| ministral-3-14b+fix | 191 | 67.5 (151) | 84.0 | 0.994 | 48.7 (191) | 3.64 (96) | 59.7 | 4 | 0.0 | {'word not allowed': 9} |

Judge: llama3.1:8b; the agents' own messages score 3.09 on 100 tickets; judge failed 0 times; sample 100 tickets per contestant.
95% margin on a share near 50% with N = 200: about 6.9 points.
Reference asks that fell back to the whole message (under 4 words after cleaning): 7. AI approval: not filed: run locally and offline on this laptop under the 13 Oct reading; CEVA's written OK (D1) pending.

- A failed model draft is replaced by the rules draft in the system view (what the agent would see); the model view counts safe drafts only.
- Right ask: the agent's main kind of ask (keyword rules on the agent's message) is among the kinds found in the draft's ask. Tickets whose agent ask has no recognised kind are not in the right-ask denominator.
- Values kept: the agent's values (codes, counts, dates, sites) also in the full draft; invented: values in the draft that are not in the email (must be 0).
- Meaning: cosine of the two asks; rescaled 0 = unrelated-pair median, 1 = human-pair median; at human level = rescaled >= 1.
- The judge is a second local model, blind to the answer key and the contestant; its column is indicative until it is compared with the agents' own ratings.
- One made-up email is 100/N points; on the made-up set only big gaps mean anything. Run locally, offline; counts only in this file.
