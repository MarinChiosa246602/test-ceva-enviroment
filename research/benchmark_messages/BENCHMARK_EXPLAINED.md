# The draft benchmark, explained (29 Nov 2026)

How we measure the first message the helper drafts for the warehouse colleague, what each number means,
where each one is weak, and how far we can trust it. Counts only: every example below is **made up**.

- Code: [run_benchmark.py](run_benchmark.py), [scores.py](scores.py), [contestants.py](contestants.py);
  extra checks: [benchmark_checks.py](benchmark_checks.py), [run_extra_checks.py](run_extra_checks.py).
- Results: [results_real_2026-11-09.md](results_real_2026-11-09.md) (the 9 Nov run),
  [results_real_2026-11-27-fix.md](results_real_2026-11-27-fix.md) (draft step version 2),
  [model_comparison_2026-11-28.md](model_comparison_2026-11-28.md), and the extra checks in
  [extra_checks_2026-11-29.md](extra_checks_2026-11-29.md).
- Not in the repo: the plan of 8 Nov (`CEVA_SSA_Message_Benchmark_Plan_2026-11-08.md`) and the simple
  explanation of 23 Nov. This file does not copy them; where it gives a reason for a bar that is not
  written in the code, it says **(to confirm with the 8 Nov plan)**.

---

## 1. The set-up in one paragraph

200 real test tickets (seed 42, a random sample of the 2,802 test tickets of folder 11, not stratified).
For each ticket every **contestant** writes a first message from the same input: the masked bol email, the
agent's saved subcategory (an **upper bound**: in the helper it can be empty or wrong) and the 3 closest
real agent messages of that subcategory as examples, at temperature 0. The **answer key** is the message the
agent really sent. Contestants: the **rules draft** (a fixed sentence per subcategory, no model: the baseline),
the **typical agent ask** (the most typical real agent ask for that request type and site: a human-level
reference) and the models.

**Two views.** In the **system view** a draft that fails the safety check is replaced by the rules draft of
the same ticket, because that is what the agent would see. Every row has N = 200. The bars use this view.
The **model view** counts only the safe drafts (n is shown).

**Text unit.** Most checks compare the **ask**: the request sentences without the greeting, sign-off, form
lines (`Locatie: ...`) or product lines. Values are hidden behind markers (`<<EAN_A>>`), and markers are read
as kind words (`the code`), the same on both sides.

### The running made-up example

Email (Dutch, made up):

```text
Type verzoek: Hermeting
Locatie: BFC2
EAN: 2222222222201
Probleembeschrijving: De afmetingen in het systeem kloppen niet. Het product is 30 x 20 x 10 cm
en weegt 2,5 kg. Graag opnieuw meten.
```

Agent's real message, our answer key (made up). Its ask is the first paragraph:

```text
Hi,
Could you please re-measure this item? The seller says the size in the system is wrong: it should be
30 x 20 x 10 cm and 2,5 kg.
Locatie: BFC2
EAN: 2222222222201
Thanks
```

Model draft (made up):

```text
Hi,
Could you check the size of 2222222222201 at BFC2? The seller says it is 30 x 20 x 10 cm and 2,5 kg,
not what the system shows.
Thanks
```

Rules draft for `Hermetingsverzoek`: *"Could you please re-measure this item and check its dimensions and weight?"*

All numbers below for this example come from the code (`scores.py`, `benchmark_checks.py`). The one exception is the
cosine, which needs the bge-m3 model, so its value is only for illustration.

---

## 2. Every check: what, how, weak point, example

### 2.1 Safe draft (coverage)

- **What:** the draft passed the helper's safety check (no blocked word, no made-up marker, not cut off) and
  invents no value (2.4).
- **How:** `safe = draft is not None and invented_values(draft, email) == ∅`;
  Safe % = safe drafts / N.
- **Weak point:** it checks only what the rules can see. A safe draft can still ask the wrong thing.
- **Example:** the model draft is safe. A draft that contains `<<COUNT_Z>>`, a marker that is not in the
  email, is not safe and is replaced by the rules draft.

### 2.2 Right ask (right question): the main job

- **What:** does the draft ask the warehouse for the **same kind of action** as the agent?
- **How:** a keyword ruler (`scores.KINDS`) maps a text to an ordered list of kinds: `still_in_warehouse`,
  `search`, `booking`, `photo`, `measure`, `relabel`, `count`, `return`, `information`. Markers are removed
  first. The agent's **main kind** is the first kind found in the agent's ask. Then:

  `right = main_kind(agent ask) ∈ kinds(draft ask)`

  Right ask **of all** = right / N (tickets with no recognised agent kind count as not right). Right ask
  **of labelled** = right / 159, the tickets where the ruler finds a kind in the agent's ask (20.5% are
  "other").
- **Weak point:** it is a ruler on **both** sides. It misses paraphrases (*"check the size"* has no
  `measure` keyword). It takes a context word for the ask (*"we **received** a complaint, could you check
  the stickers"* becomes `booking`). It gives credit for a keyword used in context (*"the **count** is wrong;
  could you search..."* is right for a `count` ask). The agents' own typical ask scores only 62.0% of all.
- **Example:** agent ask has kinds `[measure]`. The model draft *"Could you check the size of the code..."*
  has kinds `[]`, so **right = False**, although a person would say it asks the same thing. The rules draft
  has `[measure]`, so it is right.

### 2.3 Values kept (value recall)

- **What:** the agent's values (codes, counts, dates, sites, sizes, weights) that are also in the draft.
- **How:** `values_of()` normalises values: lower case, no spaces, decimal point, Dutch and English dates to
  one key.

  `recall = |V(agent) ∩ V(draft)| / |V(agent)|`, or None when the agent message has no value.
  Reported as the mean over tickets.
- **Weak point:** it uses the **full** messages, so form lines that the draft copies from the email count
  too. Every contestant scores about 81 to 86%, so this check does not tell the models apart.
- **Example:** V(agent) = {`30x20x10cm`, `2.5kg`, `2222222222201`, `bfc2`}. The model draft has all 4, so
  recall = 4/4 = **1.0**.

### 2.4 Invented values

- **What:** values in the draft that are in neither the email nor its title.
- **How:** `invented = V(draft) − V(email ∪ extra)`, numbers included. It must be empty, and the count of
  drafts with an invented value must be 0.
- **Weak point:** it only sees values that `FINDER` recognises. A wrong fact in words (*"the seller already
  sent it back"*) is not a value.
- **Example:** a draft that says *"... 30 x 20 x 10 cm and **3 kg**"* has invented = {`3kg`}, so it is not
  safe. This check is solid: it is exact matching, and 0 invented values reached the agent in every run.

### 2.5 Meaning (cosine, rescaled, at human level)

- **What:** is the draft's ask as close in meaning to the agent's ask as two agents' messages are to each
  other?
- **How:** both asks are embedded with **bge-m3**, then
  `cos(a, b) = a·b / (‖a‖ ‖b‖)`.

  Two reference lines:
  - **ceiling** = median cosine of 1,000 **human pairs**: two real agent messages for the same request type
    and site, next to each other in time. Value: 0.689.
  - **floor** = median cosine of 1,000 **unrelated pairs**: different subcategory and different main kind.
    Value: 0.530.

  `rescaled = (cos − floor) / (ceiling − floor)`. **At human level** = rescaled ≥ 1, which means the cosine
  is at least the median human pair.
- **Weak point:** one embedding model, and the two lines are only 0.16 apart. 30 of the 1,000 unrelated
  pairs (3.0%) score above the human median. The cosine also rewards shared wording, and the human pairs
  are neighbours in time (one agent often reuses a template). So "at human level" partly means "sounds like
  the template".
- **Example (illustrative cosine):** cos = 0.66 gives rescaled = (0.66 − 0.530) / (0.689 − 0.530) =
  **0.82**, so the draft is **not** at human level, although it asks the right thing.

### 2.6 Word overlap: chrF and ROUGE-L (new, next to meaning)

- **What:** how much of the agent's wording the draft reuses. It is a cheap check that needs no model, so we
  can ask whether "meaning" is just overlap.
- **How:**
  - **chrF** (β = 2): for character n-grams n = 1..6, with spaces removed, compute
    `P_n = matched / draft n-grams` and `R_n = matched / agent n-grams`. Then P and R are the means over n,
    and `chrF = (1 + β²) P R / (β² P + R)`, from 0 to 100.
  - **ROUGE-L**: with LCS = the longest common word subsequence, P = LCS / draft words and
    R = LCS / agent words, and `F1 = 2PR / (P + R)`.
- **Weak point:** synonyms score low and a copied wrong ask scores high.
- **Example:** model ask vs agent ask gives chrF **52.1** and ROUGE-L **43.1**. The rules sentence gives chrF
  41.3 and ROUGE-L 47.4, so the two overlap scores already disagree on which draft is closer.

### 2.7 Length

- **What:** words of the draft's ask minus words of the agent's ask, and the share over the rule of
  3 sentences or 60 words (rule of 12 Oct).
- **Weak point:** it is descriptive only, with no bar.
- **Example:** 26 − 24 = **+2** words, not over the rule.

### 2.8 Judge (1 to 5)

- **What:** a second local model (llama3.1:8b) scores the draft's ask from 1 to 5 against a rubric
  (`scores.RUBRIC`). It sees the masked email and the subcategory. It does not see the answer key or the
  contestant name. It judges 100 tickets per contestant (seed 42), with the agent's own ask as a sanity
  row.
- **How:** we report the mean score and the share of 4s and 5s.
- **Weak point:** it is not compared with people. It scores **every model above the agents' own messages**
  (version 2: 3.65 and 3.15 vs 3.09), so it rewards polished style. On the same rules texts it gave mean
  2.60 on 9 Nov and 2.44 on 27 Nov, and 4-or-5 dropped from 23% to 17%, so it is not perfectly repeatable
  across machines.
- **Example:** our model draft would likely get a 4 (right ask, right reason, slightly vague). Code checks
  the values, not the judge.

---

## 3. The four bars (team decision of 8 Nov)

A model passes only if **all four** hold in the system view, against the rules draft of the same run:

| Bar | Needed | Why (our reading, to confirm with the 8 Nov plan) |
|---|---|---|
| 1. Right ask of all | ≥ rules + 10 points = **65.0%** | the model must beat the free, no-model draft by more than the about 7-point noise of 200 tickets, or it is not worth running |
| 2. At human level | ≥ rules = **32.5%** | a model must not sound less like an agent than a fixed sentence |
| 3. Invented values that reach the agent | **0** | a wrong EAN or count sent to the warehouse is a real error; no trade-off allowed |
| 4. Safe drafts | ≥ **85%** | at most about 1 in 7 drafts falls back to the rules draft, otherwise the model is rarely seen |

Two facts about bar 1 shown by the checks below: the agents' own typical ask (62.0%, range 55.1 to 68.4)
would fail it, and "+10 points" compares two shares, whose difference has more noise than one share
(about ±9.8 points for two independent samples, less when paired). The paired test (4.2) is the right
yardstick for "really better".

---

## 4. The extra checks (results in [extra_checks_2026-11-29.md](extra_checks_2026-11-29.md))

We ran six checks. Three of them run on the **real counts** already in the repo (4.1, 4.2, 4.5). The other
three run on **made-up** data (4.3, 4.4) or on what the results files already show (4.6). Each comes with
code for the local, exact version on real per-ticket rows.

### 4.1 A range for every percent (Wilson, and bootstrap)

- **Wilson 95%:** with p = k/n and z = 1.96,
  `centre = (p + z²/2n) / (1 + z²/n)` and
  `half = z √(p(1−p)/n + z²/4n²) / (1 + z²/n)`.
  The range stays inside [0, 1], which matters for the 97 to 100% safety shares.
- **Bootstrap** (local, `--per-ticket`): draw 200 tickets with replacement 2,000 times and take the 2.5th
  and 97.5th percentiles. For one share it gives almost the same range as Wilson (a test checks this).
- **Result, version 2 (27 Nov):**

  | Contestant | Right ask of all | At human level | Safe |
  |---|---|---|---|
  | rules | 55.0% (48.1 to 61.7) | 32.5% (26.4 to 39.3) | 100% (98.1 to 100) |
  | typical | 62.0% (55.1 to 68.4) | 59.0% (52.1 to 65.6) | 100% (98.1 to 100) |
  | qwen3-4b+fix | 38.5% (32.0 to 45.4) | 47.0% (40.2 to 53.9) | 97.0% (93.6 to 98.6) |
  | ministral-3-14b+fix | 53.5% (46.6 to 60.3) | 47.0% (40.2 to 53.9) | 95.5% (91.7 to 97.6) |

  A share near 50% on 200 tickets has a range about ±7 points wide. The judge's 4-or-5 share is on
  100 tickets, so about ±10.

### 4.2 Is one model really better? (McNemar, paired)

- **Exact McNemar:** on the same tickets, let b = tickets only A gets right and c = tickets only B gets
  right. If A and B are equally good, the b + c disagreements split 50/50, so
  `p = 2 · P(X ≤ min(b, c))` with `X ~ Binomial(b + c, ½)`.
- **From counts only:** the repo holds k_A and k_B, not b and c. We know `b − c = k_A − k_B`. The
  disagreements b + c lie between |k_A − k_B| and `min(k_A + k_B, 2n − k_A − k_B)`. We compute p at every
  possible b + c and report the **range**:
  - **real**: even the largest p is < 0.05;
  - **noise**: even the smallest p is ≥ 0.05;
  - **open**: it depends on the pairing, so run `--per-ticket` locally to settle it.
- **Result (version 2):**
  - **14B vs Qwen3-4B on right ask:** +15.0 points, p between < 0.0001 and **0.032**. Real.
  - **Rules vs 14B on right ask:** +1.5 points (3 tickets), p between 0.25 and 0.88. A 3-ticket gap cannot
    reach significance at n = 200 under any pairing (the smallest possible p is 0.25). So we cannot detect a
    difference between the 14B and the free rules draft; this is not proof that they are equal.
  - **Rules vs Qwen3-4B:** rules is better by 16.5 points. Real.
  - **14B vs Qwen3-4B on human level:** 0 points. Noise.
  - **Typical vs 14B on right ask:** +8.5 points. Open.

### 4.3 Validate the keyword ruler (made-up hand labels)

- **Data:** [data/ruler_labels_made_up.json](data/ruler_labels_made_up.json) holds 50 made-up pairs of an
  agent ask and a draft ask. Each pair has a hand label for the agent's main kind and for **same ask yes/no**.
  We wrote both the phrasing and the labels, knowing the keyword list, and we put hard cases in on purpose.
  So this check shows **which failure modes exist**. Its percents describe only the mix we chose; they are
  **not** an estimate of how often the ruler fails on real tickets. That rate has to come from 50 real drafts
  labelled on the laptop.
- **Metrics:**
  - agreement = (TP + TN) / scored;
  - precision = TP / (TP + FP);
  - recall = TP / (TP + FN);
  - Cohen's κ = (p_o − p_e) / (1 − p_e), with p_e = Σ_label share_ruler · share_hand. κ = 0 is chance
    level, κ = 1 is perfect.
- **Result (on this chosen mix only):**
  - Agent main kind: 43 of 50 match the hand label, κ = 0.84.
  - Right-ask decision: the ruler agrees with the hand label on 34 of the 47 it scores (κ = 0.34); 3 are
    not scored at all.
  - Precision 27 of 30, recall 27 of 37: in these pairs the ruler rarely gives false credit, and it misses
    true matches more often.
  - The tooling works end to end: the same command takes the real labelled file (`--ruler-labels`).
- **Failure modes found** (16 disagreements; the counts are examples, not rates):
  - 6 are draft paraphrases with no matching keyword (*size*, *barcode*, *arrived*, *where are*, *check
    the item*), or a near kind (*still in the warehouse* for a *search*);
  - 4 come from a context word taken as the agent's ask (*"the photo the seller sent"*, *"we received a
    complaint"*, *"can you tell me"* twice);
  - 3 are a keyword in context giving false credit;
  - 3 agent asks were not recognised at all.

### 4.4 Word overlap next to meaning (made-up)

- **Made-up set (8 emails):** the second human message vs the first gives median chrF 48.2 and ROUGE-L 49.8.
  The rules sentence gives chrF 26.5 and ROUGE-L 34.5. The human is above rules on chrF in 8 of 8.
- **Does overlap find the right ask?** On the 50 labelled pairs, the AUC (the share of same/different pairs
  where the same-ask draft scores higher) is **63.1%** for chrF and 61.6% for ROUGE-L, where 50% is no signal.
  So overlap is a weak signal of the right ask. The meaning score is built on similar surface cues and needs
  the same check with bge-m3, which can be done locally.
- From now on `run_benchmark.py` writes chrF and ROUGE-L for every draft (per-ticket file and model-view
  medians), so the next real run has them next to the cosine.

### 4.5 Why drafts fail (error analysis, real counts)

Groups come from the safety-check problems (`benchmark_checks.problem_group`). Shares are % of all 200 tickets.

| Model | Failed | Blocked word | Made-up placeholder | Cut off |
|---|---|---|---|---|
| qwen3-4b (v1, 9 Nov) | 19 (9.5%) | 11 (5.5%) | 8 (4.0%) | 0 |
| ministral-3-8b (v1) | 39 (19.5%) | 17 (8.5%) | 22 (11.0%) | 0 |
| gemma-4-e4b (v1) | 38 (19.0%) | 21 (10.5%) | 11 (5.5%) | 6 (3.0%) |
| qwen3-4b+fix (v2) | 6 (3.0%) | 6 (3.0%) | 0 | 0 |
| ministral-3-14b+fix (v2) | 9 (4.5%) | 9 (4.5%) | 0 | 0 |

Version 2 removed every made-up placeholder failure. The blocked word is now the only cause left. The
results file keeps only the top 5 problem kinds, and one draft can have two problems.

### 4.6 Judge and meaning sanity (from the results files)

- **Judge:** every model scores above the agents' own messages, and the same rules texts moved by 0.16
  points between two runs. See 2.8.
- **Meaning:** the ceiling and floor medians are 0.16 apart, and 3.0% (2.1 to 4.3) of unrelated pairs score
  above the human median.

### Ready to run but not run yet (need people, Ollama or the real per-ticket files)

- **People check / second judge:** `run_extra_checks.py --ratings file.csv`, with columns `item`, one column per
  rater and optional `judge`. It gives same-score %, within-one %, quadratic-weighted κ
  (`κ_w = 1 − Σ w_ij O_ij / Σ w_ij E_ij`, with `w_ij = (i − j)² / 16`) and κ on "4 or 5". The plan: each of
  us rates the same 30 made-up drafts blind (for example the 50 in the ruler file), then we add the judge's
  scores as a column.
- **Exact paired tests and bootstrap on real data:** `run_extra_checks.py --per-ticket <local per_ticket.csv>`.
  The ticket ids are never written out.
- **Real ruler check:** label 50 real drafts **on the laptop** in the same JSON format and run
  `--ruler-labels <local file>`. Only the counts are written.
- **A second meaning model:** run `run_benchmark.py --embed <other model> --date 2026-11-09` locally. The
  drafts come from the cache, so only the embeddings are new.
- **Pairwise judging (A vs B):** not built yet. It is the next step if the people check shows the 1-to-5
  score is unreliable.

---

## 5. What we can trust, and what not yet

**We can trust:**

- **Invented values = 0** and the **safety shares**. Both are exact code checks, and the ranges are narrow
  (version 2: 97.0% safe, range 93.6 to 98.6).
- **The error analysis.** Version 2 removed the made-up placeholder failures; blocked words remain
  (3 to 4.5%).
- **Big paired gaps on the right ask.** The 14B asks the right question more often than Qwen3-4B (+15
  points, real whatever the pairing), and the rules draft beats Qwen3-4B (+16.5, real). These hold even if
  the ruler is biased, *as long as the bias is the same for both models*.
- **The tools themselves.** On the made-up set the second human is above the rules sentence on chrF in 8
  of 8, and 135 tests on made-up data pass. This is a sanity check of the code, not a result about drafts.

**We cannot trust yet:**

- **The absolute right-ask percent and bar 1 (65%).** The agents' own typical ask scores 62.0% (55.1 to
  68.4), below the 65% bar. The made-up check shows four ways the ruler can be wrong: paraphrase or near
  kind, a context word read as the agent's ask, a keyword in context, and an unrecognised agent ask. How often
  this happens on real tickets is **unknown** until the real 50 are labelled. A model that paraphrases more
  (the bigger models) may be undercounted more, so even the model ranking is not safe where the gaps are
  small.
- **"The 14B is as good as the rules draft at the right ask":** this is noise (+1.5 points, p ≥ 0.25). We
  can say neither "better" nor "worse".
- **"At human level"** as "human quality". It is one embedding model, the lines are 0.16 apart, 3% of
  unrelated pairs pass the human line, and overlap alone only weakly tracks the right ask (AUC about 62%).
- **The judge.** It is not compared with people, it ranks every model above the agents, and it moved by
  6 points (4-or-5 share) on identical texts between two runs. Use it as a direction only.
- **Everything as a field result.** Every contestant got the saved subcategory (an upper bound). It is one
  sample of 200 tickets, and margins are ±7 points per share (±10 for the judge).

**Next, in order:**

1. Label 50 real drafts by hand on the laptop and run `--ruler-labels`. This decides whether bar 1 can be
   kept.
2. Run `--per-ticket` locally to turn the "open" pairs into exact p-values.
3. Do the people check on 30 made-up drafts against the judge.
4. Add a second embedding model for the meaning check.
