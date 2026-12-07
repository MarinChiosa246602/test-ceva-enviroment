# Extra checks of the message benchmark, 2026-11-29

Counts, percents and 95% ranges only. Explanation of every check: [BENCHMARK_EXPLAINED.md](BENCHMARK_EXPLAINED.md).

## results_real_2026-11-09 (200 tickets)

### 1. Every percent with its Wilson 95% range (system view)

| Contestant | Safe | Right ask of all | Right ask of labelled | At human level | Judge 4 or 5 |
|---|---|---|---|---|---|
| rules | 100.0% (98.1 to 100.0; 200 of 200) | 55.0% (48.1 to 61.7; 110 of 200) | 69.2% (61.6 to 75.8; 110 of 159) | 32.5% (26.4 to 39.3; 65 of 200) | 23.0% (15.8 to 32.2; 23 of 100) |
| typical | 100.0% (98.1 to 100.0; 200 of 200) | 62.0% (55.1 to 68.4; 124 of 200) | 78.0% (70.9 to 83.7; 124 of 159) | 59.0% (52.1 to 65.6; 118 of 200) | 25.0% (17.5 to 34.3; 25 of 100) |
| qwen3-4b | 90.5% (85.6 to 93.8; 181 of 200) | 36.5% (30.1 to 43.4; 73 of 200) | 45.9% (38.4 to 53.7; 73 of 159) | 50.5% (43.6 to 57.4; 101 of 200) | 47.0% (37.5 to 56.7; 47 of 100) |
| ministral-3-8b | 80.5% (74.5 to 85.4; 161 of 200) | 49.5% (42.6 to 56.4; 99 of 200) | 62.3% (54.5 to 69.4; 99 of 159) | 37.0% (30.6 to 43.9; 74 of 200) | 57.0% (47.2 to 66.3; 57 of 100) |
| gemma-4-e4b | 81.0% (75.0 to 85.8; 162 of 200) | 44.5% (37.8 to 51.4; 89 of 200) | 56.0% (48.2 to 63.5; 89 of 159) | 41.5% (34.9 to 48.4; 83 of 200) | 56.0% (46.2 to 65.3; 56 of 100) |

### 2. Is one contestant really better? McNemar p-value range from the counts

Only the counts left the laptop, so the per-ticket pairing is unknown. The p-value lies between p min (all disagreements one way) and p max (as many disagreements as the counts allow). **real** = p max < 0.05 (real whatever the pairing); **noise** = p min >= 0.05 (no pairing makes it real); **open** = depends on the pairing (run the exact test locally on per_ticket.csv).

| Pair | Right ask gap (points) | p min to p max | Verdict | At human gap (points) | p min to p max | Verdict |
|---|---|---|---|---|---|---|
| rules vs typical | -7.0 | 0.0001 to 0.3130 | open | -26.5 | <0.0001 to 0.0001 | real |
| rules vs qwen3-4b | +18.5 | <0.0001 to 0.0076 | real | -18.0 | <0.0001 to 0.0064 | real |
| rules vs ministral-3-8b | +5.5 | 0.0010 to 0.4694 | open | -4.5 | 0.0039 to 0.4976 | open |
| rules vs gemma-4-e4b | +10.5 | <0.0001 to 0.1561 | open | -9.0 | <0.0001 to 0.1621 | open |
| typical vs qwen3-4b | +25.5 | <0.0001 to 0.0003 | real | +8.5 | <0.0001 to 0.2342 | open |
| typical vs ministral-3-8b | +12.5 | <0.0001 to 0.0709 | open | +22.0 | <0.0001 to 0.0018 | real |
| typical vs gemma-4-e4b | +17.5 | <0.0001 to 0.0127 | real | +17.5 | <0.0001 to 0.0157 | real |
| qwen3-4b vs ministral-3-8b | -13.0 | <0.0001 to 0.0563 | open | +13.5 | <0.0001 to 0.0491 | real |
| qwen3-4b vs gemma-4-e4b | -8.0 | <0.0001 to 0.2385 | open | +9.0 | <0.0001 to 0.2100 | open |
| ministral-3-8b vs gemma-4-e4b | +5.0 | 0.0020 to 0.5117 | open | -4.5 | 0.0039 to 0.5233 | open |

### 3. The four bars of 8 Nov, with ranges

| Model | Bar 1 right ask (needed) | Bar 2 human level (needed) | Bar 3 invented 0 | Bar 4 safe >= 85 |
|---|---|---|---|---|
| qwen3-4b | fail: 36.5 (30.1 to 43.4) vs 65.0 | pass: 50.5 (43.6 to 57.4) vs 32.5 | pass | pass: 90.5 (85.6 to 93.8) vs 85.0 |
| ministral-3-8b | fail: 49.5 (42.6 to 56.4) vs 65.0 | pass: 37.0 (30.6 to 43.9) vs 32.5, bar inside range | pass | fail: 80.5 (74.5 to 85.4) vs 85.0, bar inside range |
| gemma-4-e4b | fail: 44.5 (37.8 to 51.4) vs 65.0 | pass: 41.5 (34.9 to 48.4) vs 32.5 | pass | fail: 81.0 (75.0 to 85.8) vs 85.0, bar inside range |

### 4. Why drafts fail (error analysis; % of all tickets)

| Model | Failed drafts | Groups |
|---|---|---|
| qwen3-4b | 9.5% (6.2 to 14.4; 19 of 200) | blocked word: 5.5% (3.1 to 9.6; 11 of 200); made-up placeholder: 4.0% (2.0 to 7.7; 8 of 200) |
| ministral-3-8b | 19.5% (14.6 to 25.5; 39 of 200) | made-up placeholder: 11.0% (7.4 to 16.1; 22 of 200); blocked word: 8.5% (5.4 to 13.2; 17 of 200) |
| gemma-4-e4b | 19.0% (14.2 to 25.0; 38 of 200) | blocked word: 10.5% (7.0 to 15.5; 21 of 200); made-up placeholder: 5.5% (3.1 to 9.6; 11 of 200); cut off: 3.0% (1.4 to 6.4; 6 of 200) |

### 5. Judge and meaning sanity

- Judge llama3.1:8b: the agents' own messages score 3.06; contestants scoring above the agents: gemma-4-e4b, ministral-3-8b, qwen3-4b.
- Meaning (bge-m3): ceiling median 0.689, floor median 0.53, gap 0.159; unrelated pairs above the human median: 3.0% (2.1 to 4.3; 30 of 1000).

## results_real_2026-11-27-fix (200 tickets)

### 1. Every percent with its Wilson 95% range (system view)

| Contestant | Safe | Right ask of all | Right ask of labelled | At human level | Judge 4 or 5 |
|---|---|---|---|---|---|
| rules | 100.0% (98.1 to 100.0; 200 of 200) | 55.0% (48.1 to 61.7; 110 of 200) | 69.2% (61.6 to 75.8; 110 of 159) | 32.5% (26.4 to 39.3; 65 of 200) | 17.0% (10.9 to 25.5; 17 of 100) |
| typical | 100.0% (98.1 to 100.0; 200 of 200) | 62.0% (55.1 to 68.4; 124 of 200) | 78.0% (70.9 to 83.7; 124 of 159) | 59.0% (52.1 to 65.6; 118 of 200) | 24.0% (16.7 to 33.2; 24 of 100) |
| qwen3-4b+fix | 97.0% (93.6 to 98.6; 194 of 200) | 38.5% (32.0 to 45.4; 77 of 200) | 48.4% (40.8 to 56.1; 77 of 159) | 47.0% (40.2 to 53.9; 94 of 200) | 50.0% (40.4 to 59.6; 50 of 100) |
| ministral-3-14b+fix | 95.5% (91.7 to 97.6; 191 of 200) | 53.5% (46.6 to 60.3; 107 of 200) | 67.3% (59.7 to 74.1; 107 of 159) | 47.0% (40.2 to 53.9; 94 of 200) | 67.0% (57.3 to 75.4; 67 of 100) |

### 2. Is one contestant really better? McNemar p-value range from the counts

Only the counts left the laptop, so the per-ticket pairing is unknown. The p-value lies between p min (all disagreements one way) and p max (as many disagreements as the counts allow). **real** = p max < 0.05 (real whatever the pairing); **noise** = p min >= 0.05 (no pairing makes it real); **open** = depends on the pairing (run the exact test locally on per_ticket.csv).

| Pair | Right ask gap (points) | p min to p max | Verdict | At human gap (points) | p min to p max | Verdict |
|---|---|---|---|---|---|---|
| rules vs typical | -7.0 | 0.0001 to 0.3130 | open | -26.5 | <0.0001 to 0.0001 | real |
| rules vs qwen3-4b+fix | +16.5 | <0.0001 to 0.0190 | real | -14.5 | <0.0001 to 0.0261 | real |
| rules vs ministral-3-14b+fix | +1.5 | 0.2500 to 0.8825 | noise | -14.5 | <0.0001 to 0.0261 | real |
| typical vs qwen3-4b+fix | +23.5 | <0.0001 to 0.0011 | real | +12.0 | <0.0001 to 0.0932 | open |
| typical vs ministral-3-14b+fix | +8.5 | <0.0001 to 0.2183 | open | +12.0 | <0.0001 to 0.0932 | open |
| qwen3-4b+fix vs ministral-3-14b+fix | -15.0 | <0.0001 to 0.0322 | real | +0.0 | 1.0000 to 1.0000 | noise |

### 3. The four bars of 8 Nov, with ranges

| Model | Bar 1 right ask (needed) | Bar 2 human level (needed) | Bar 3 invented 0 | Bar 4 safe >= 85 |
|---|---|---|---|---|
| qwen3-4b+fix | fail: 38.5 (32.0 to 45.4) vs 65.0 | pass: 47.0 (40.2 to 53.9) vs 32.5 | pass | pass: 97.0 (93.6 to 98.6) vs 85.0 |
| ministral-3-14b+fix | fail: 53.5 (46.6 to 60.3) vs 65.0 | pass: 47.0 (40.2 to 53.9) vs 32.5 | pass | pass: 95.5 (91.7 to 97.6) vs 85.0 |

### 4. Why drafts fail (error analysis; % of all tickets)

| Model | Failed drafts | Groups |
|---|---|---|
| qwen3-4b+fix | 3.0% (1.4 to 6.4; 6 of 200) | blocked word: 3.0% (1.4 to 6.4; 6 of 200) |
| ministral-3-14b+fix | 4.5% (2.4 to 8.3; 9 of 200) | blocked word: 4.5% (2.4 to 8.3; 9 of 200) |

### 5. Judge and meaning sanity

- Judge llama3.1:8b: the agents' own messages score 3.09; contestants scoring above the agents: ministral-3-14b+fix, qwen3-4b+fix.
- Meaning (bge-m3): ceiling median 0.69, floor median 0.53, gap 0.16; unrelated pairs above the human median: 3.0% (2.1 to 4.3; 30 of 1000).

## Keyword ruler against hand labels (made-up)

Source: ruler_labels_made_up.json (50 made-up agent asks and drafts). Phrasing and labels were written by us, knowing the keyword list, with hard cases on purpose: the counts show WHICH failure modes exist; the percents and ranges describe this chosen mix only, not the ruler's error rate on real tickets.

- Agent's main kind found by the ruler: 86.0% (73.8 to 93.0; 43 of 50); kappa 0.841 (0.728 to 0.951); agent ask not recognised: 6.0% (2.1 to 16.2; 3 of 50).
- Right-ask decision vs a person: scored 47 of 50 (not scored: 3); agreement 72.3% (58.2 to 83.1; 34 of 47); kappa 0.342 (0.052 to 0.597).
- Ruler says right and a person agrees (precision): 90.0% (74.4 to 96.5; 27 of 30); a person says right and the ruler agrees (recall): 73.0% (57.0 to 84.6; 27 of 37). True pos 27, false pos 3, false neg 10, true neg 7.
- Right ask of all items: person 80.0% (67.0 to 88.8; 40 of 50), ruler 60.0% (46.2 to 72.4; 30 of 50).
- The 8 made-up emails: ruler main kind equals the set's ask_kinds label on 100.0% (67.6 to 100.0; 8 of 8) (the labels came with the set and may follow the ruler: a consistency check, not evidence).

## Word overlap next to meaning (made-up)

- Made-up set (8 emails), median against the first human message: rules chrF 26.5, ROUGE-L 34.5; second human chrF 48.2, ROUGE-L 49.8; second human above rules on chrF: 100.0% (67.6 to 100.0; 8 of 8).
- Does chrf tell a same-ask draft from a different-ask draft? AUC 63.1% (50% = no signal); median 47.9 same ask (n 40) vs 39.0 different ask (n 10).
- Does rouge_l tell a same-ask draft from a different-ask draft? AUC 61.6% (50% = no signal); median 50.0 same ask (n 40) vs 40.4 different ask (n 10).
