# Message benchmark: real set, 2026-11-09 (UPPER BOUND: the agent's saved Subcategory was given to every contestant)

Tickets: 200; a seeded random sample of the test split (not stratified by subcategory) (reference ask recognised on 159; other: 20.5%). Subcategory: the agent's saved Subcategory (upper bound: the helper's proposal can be empty). Examples: draft._examples(): the 3 closest real learn messages of the same subcategory. Embedding: bge-m3. Text unit: the written ask only, markers replaced by kind words, both sides.

Human-pair line (ceiling): median 0.689 (Q1 0.614, Q3 0.794) on 1000 of 4624 pairs: two real agent messages, same request type and site, next to each other in time (non-overlapping). Unrelated-pair line (floor): median 0.53 (Q1 0.491, Q3 0.576) on 1000 pairs from 159 references with a recognised ask; 30 floor pairs above the ceiling median.

## Main table (system view: a failed model draft is replaced by the rules draft; same N for every row)

| Contestant | N | Safe % (n) | Right ask of all % | Right ask of labelled % (n) | Values kept % mean (median) | Invented drafts | Cosine median | Rescaled median | At human level % (n) | Judge mean (4 or 5 %) (n) | Seconds median (p95) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rules | 200 | 100.0 (200) | 55.0 | 69.2 (159) | 83.9 (100.0) | 0 | 0.629 | 0.623 | 32.5 (200) | 2.6 (23.0) (100) | 0.0 (0.0) |
| typical | 200 | 100.0 (200) | 62.0 | 78.0 (159) | 80.6 (100.0) | 0 | 0.73 | 1.255 | 59.0 (200) | 2.54 (25.0) (100) | 0.0 (0.04) |
| qwen3-4b | 200 | 90.5 (181) | 36.5 | 45.9 (159) | 82.9 (100.0) | 0 | 0.689 | 1.0 | 50.5 (200) | 3.18 (47.0) (100) | 1.2 (2.6) |
| ministral-3-8b | 200 | 80.5 (161) | 49.5 | 62.3 (159) | 83.4 (100.0) | 0 | 0.661 | 0.821 | 37.0 (200) | 3.45 (57.0) (100) | 2.7 (12.0) |
| gemma-4-e4b | 200 | 81.0 (162) | 44.5 | 56.0 (159) | 83.2 (100.0) | 0 | 0.666 | 0.855 | 41.5 (200) | 3.48 (56.0) (100) | 1.0 (1.6) |

## Model view (safe drafts only)

| Contestant | n safe | Right ask of labelled % (n) | Values kept % mean | Rescaled median | At human level % (n) | Judge mean (n) | Extra asks % | Words diff median | Over 3 sentences or 60 words % | Problem kinds |
|---|---|---|---|---|---|---|---|---|---|---|
| rules | 200 | 69.2 (159) | 83.9 | 0.623 | 32.5 (200) | 2.6 (100) | 31.0 | -7.0 | 0.0 | {} |
| typical | 200 | 78.0 (159) | 80.6 | 1.255 | 59.0 (200) | 2.54 (100) | 22.0 | -2.0 | 0.0 | {} |
| qwen3-4b | 181 | 47.2 (144) | 84.4 | 1.075 | 54.7 (181) | 3.15 (94) | 41.4 | -3 | 0.0 | {'word not allowed': 11, 'markers the model made up': 8} |
| ministral-3-8b | 161 | 64.6 (127) | 84.2 | 0.799 | 38.5 (161) | 3.48 (83) | 61.5 | 2 | 1.2 | {'markers the model made up': 22, 'word not allowed': 17} |
| gemma-4-e4b | 162 | 54.3 (129) | 85.8 | 0.94 | 46.9 (162) | 3.6 (81) | 35.2 | -2.0 | 0.0 | {'word not allowed': 21, 'markers the model made up': 11, "the model's answer was cut off": 6} |

Judge: llama3.1:8b; the agents' own messages score 3.06 on 100 tickets; judge failed 0 times; sample 100 tickets per contestant.
95% margin on a share near 50% with N = 200: about 6.9 points.
Reference asks that fell back to the whole message (under 4 words after cleaning): 7. AI approval: not filed: run locally and offline on this laptop under the 13 Oct reading; CEVA's written OK (D1) pending.

- A failed model draft is replaced by the rules draft in the system view (what the agent would see); the model view counts safe drafts only.
- Right ask: the agent's main kind of ask (keyword rules on the agent's message) is among the kinds found in the draft's ask. Tickets whose agent ask has no recognised kind are not in the right-ask denominator.
- Values kept: the agent's values (codes, counts, dates, sites) also in the full draft; invented: values in the draft that are not in the email (must be 0).
- Meaning: cosine of the two asks; rescaled 0 = unrelated-pair median, 1 = human-pair median; at human level = rescaled >= 1.
- The judge is a second local model, blind to the answer key and the contestant; its column is indicative until it is compared with the agents' own ratings.
- One made-up email is 100/N points; on the made-up set only big gaps mean anything. Run locally, offline; counts only in this file.
