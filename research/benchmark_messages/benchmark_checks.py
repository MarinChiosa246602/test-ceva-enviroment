"""Extra checks of the message benchmark: how far can we trust its numbers?

Pure Python (no numpy, no Ollama), so every function runs in the tests on made-up data.

  wilson()            95% interval of a share from a count (k of n): works on the counts-only results files
  bootstrap_share()   the same from per-ticket 0/1 rows (resampling tickets); close to wilson() for one share
  bootstrap_diff()    95% interval of the gap between two contestants on the SAME tickets (paired)
  mcnemar_exact()     paired test on the same tickets: b = A right & B wrong, c = A wrong & B right
  mcnemar_bounds()    the McNemar p-value range that two shares on the same n allow, when the per-ticket
                      pairing is not available (only the counts left the laptop)
  cohen_kappa()       agreement of two raters beyond chance (ruler vs hand labels, judge vs judge)
  weighted_kappa()    the same for 1-to-5 scores, with quadratic weights (a 4 vs 5 counts less than 1 vs 5)
  chrf(), rouge_l()   word / character overlap with the agent's message, next to the meaning score
  problem_group()     the error analysis: one group per safety-check problem

Plan: CEVA_SSA_Message_Benchmark_Plan_2026-11-08.md; explanation: BENCHMARK_EXPLAINED.md.
"""

import math
import random
import re
from collections import Counter

Z95 = 1.959964


# ---------------------------------------------------------------- one share with a range
def wilson(k, n, z=Z95):
    """Wilson 95% interval of the share k/n, as (low, high) between 0 and 1; (None, None) when n is 0.

    p = k/n;  centre = (p + z^2/2n) / (1 + z^2/n);  half = z * sqrt(p(1-p)/n + z^2/4n^2) / (1 + z^2/n).
    Better than p +- 1.96 sqrt(p(1-p)/n) near 0% or 100% (it never leaves [0, 1]).
    """
    if not n:
        return None, None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    low = 0.0 if k == 0 else max(0.0, centre - half)
    high = 1.0 if k == n else min(1.0, centre + half)
    return low, high


def share(k, n):
    """{"k", "n", "pct", "low", "high"}: a count as a percent with its Wilson 95% range (one decimal)."""
    lo, hi = wilson(k, n)
    return {
        "k": k,
        "n": n,
        "pct": round(100 * k / n, 1) if n else None,
        "low": round(100 * lo, 1) if n else None,
        "high": round(100 * hi, 1) if n else None,
    }


def count_from_pct(pct, n):
    """The count behind a percent of the results file (pct rounded to 0.1, so the count is exact for n <= 1000)."""
    if pct is None or not n:
        return None
    return round(pct * n / 100)


# ---------------------------------------------------------------- bootstrap on per-ticket rows
def _percentile(sorted_vals, q):
    """The q-quantile (0..1) of a sorted list, by linear interpolation."""
    if not sorted_vals:
        return None
    pos = q * (len(sorted_vals) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def bootstrap_share(values, reps=2000, seed=42):
    """Percent of 1s in a list of 0/1 with a 95% percentile-bootstrap range (tickets drawn with replacement).

    None values are left out (not in the denominator). Returns {"n", "pct", "low", "high"}.
    """
    vals = [int(v) for v in values if v is not None]
    n = len(vals)
    if not n:
        return {"n": 0, "pct": None, "low": None, "high": None}
    rng = random.Random(seed)  # noqa: S311  (a seeded resample, not cryptography)
    means = sorted(sum(rng.choices(vals, k=n)) / n for _ in range(reps))
    return {
        "n": n,
        "pct": round(100 * sum(vals) / n, 1),
        "low": round(100 * _percentile(means, 0.025), 1),
        "high": round(100 * _percentile(means, 0.975), 1),
    }


def bootstrap_diff(a, b, reps=2000, seed=42):
    """Gap A minus B in points on the same tickets, with a paired 95% bootstrap range.

    a, b: 0/1 lists in the same ticket order; a ticket with None on either side is left out. The ticket is the
    unit that is resampled, so the pairing is kept. Returns {"n", "diff", "low", "high"}.
    """
    pairs = [(int(x), int(y)) for x, y in zip(a, b, strict=True) if x is not None and y is not None]
    n = len(pairs)
    if not n:
        return {"n": 0, "diff": None, "low": None, "high": None}
    rng = random.Random(seed)  # noqa: S311  (a seeded resample, not cryptography)
    diffs = []
    for _ in range(reps):
        draw = rng.choices(pairs, k=n)
        diffs.append(sum(x - y for x, y in draw) / n)
    diffs.sort()
    return {
        "n": n,
        "diff": round(100 * sum(x - y for x, y in pairs) / n, 1),
        "low": round(100 * _percentile(diffs, 0.025), 1),
        "high": round(100 * _percentile(diffs, 0.975), 1),
    }


# ---------------------------------------------------------------- paired test: McNemar
def paired_table(a, b):
    """2x2 counts of two contestants on the same tickets: both right, only A, only B, both wrong."""
    t = {"both": 0, "only_a": 0, "only_b": 0, "neither": 0}
    for x, y in zip(a, b, strict=True):
        if x is None or y is None:
            continue
        key = ("both" if y else "only_a") if x else ("only_b" if y else "neither")
        t[key] += 1
    return t


def _binom_two_sided(k, n):
    """Exact two-sided binomial p-value of k successes in n trials at p = 0.5."""
    if n == 0:
        return 1.0
    k = min(k, n - k)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def mcnemar_exact(b, c):
    """Exact McNemar p-value: under 'no difference' the b + c discordant tickets split 50/50.

    b = tickets only A gets right, c = tickets only B gets right. The tickets both get right (or wrong) say
    nothing about which one is better, so they are not in the test.
    """
    return _binom_two_sided(min(b, c), b + c)


def mcnemar_bounds(k_a, k_b, n):
    """The range of McNemar p-values that two counts on the same n tickets allow.

    Only b - c = k_a - k_b is known from the counts. The fewest discordant tickets is |k_a - k_b| (all
    disagreements go one way: smallest p); the most is min(k_a + k_b, 2n - k_a - k_b) (largest p).
    When even the largest p is under 0.05, the gap is real whatever the per-ticket pairing is.
    """
    d = k_a - k_b
    lo_disc = abs(d)
    hi_disc = min(k_a + k_b, 2 * n - k_a - k_b)
    ps = []
    for disc in range(lo_disc, hi_disc + 1):
        if (disc - abs(d)) % 2:
            continue  # b + c and b - c have the same parity
        b = (disc + d) // 2
        c = disc - b
        ps.append((mcnemar_exact(b, c), disc))
    p_min, disc_min = min(ps)
    p_max, disc_max = max(ps)
    return {
        "gap_points": round(100 * d / n, 1),
        "discordant_min": lo_disc,
        "discordant_max": hi_disc,
        "p_min": round(p_min, 4),
        "p_max": round(p_max, 4),
        "real_whatever_the_pairing": p_max < 0.05,
        "real_in_no_pairing": p_min >= 0.05,
    }


# ---------------------------------------------------------------- agreement of two raters
def cohen_kappa(r1, r2):
    """Cohen's kappa of two label lists (any labels): (p_observed - p_chance) / (1 - p_chance).

    p_chance = sum over labels of share_1(label) * share_2(label). 1 = perfect, 0 = chance level.
    Pairs with None on either side are left out. Returns None when fewer than 2 pairs remain.
    """
    pairs = [(x, y) for x, y in zip(r1, r2, strict=True) if x is not None and y is not None]
    n = len(pairs)
    if n < 2:
        return None
    po = sum(1 for x, y in pairs if x == y) / n
    c1 = Counter(x for x, _ in pairs)
    c2 = Counter(y for _, y in pairs)
    pe = sum(c1[k] * c2[k] for k in set(c1) | set(c2)) / (n * n)
    if pe >= 1:
        return 1.0 if po == 1 else 0.0
    return round((po - pe) / (1 - pe), 3)


def weighted_kappa(r1, r2, low=1, high=5):
    """Quadratic-weighted kappa of two lists of integer scores (the judge's 1 to 5).

    kappa_w = 1 - sum(w_ij * O_ij) / sum(w_ij * E_ij), w_ij = (i - j)^2 / (high - low)^2;
    O = observed pair counts, E = counts expected from the two raters' own score shares.
    """
    pairs = [(x, y) for x, y in zip(r1, r2, strict=True) if x is not None and y is not None]
    n = len(pairs)
    if n < 2:
        return None
    span = (high - low) ** 2
    c1 = Counter(x for x, _ in pairs)
    c2 = Counter(y for _, y in pairs)
    obs = sum((x - y) ** 2 / span for x, y in pairs)
    exp = sum(c1[i] * c2[j] * (i - j) ** 2 / span for i in c1 for j in c2) / n
    if exp == 0:
        return 1.0 if obs == 0 else 0.0
    return round(1 - obs / exp, 3)


def bootstrap_kappa(r1, r2, reps=1000, seed=42, weighted=False):
    """Kappa with a 95% bootstrap range (items resampled). Returns {"n", "kappa", "low", "high"}."""
    fn = weighted_kappa if weighted else cohen_kappa
    pairs = [(x, y) for x, y in zip(r1, r2, strict=True) if x is not None and y is not None]
    if len(pairs) < 2:
        return {"n": len(pairs), "kappa": None, "low": None, "high": None}
    rng = random.Random(seed)  # noqa: S311  (a seeded resample, not cryptography)
    ks = []
    for _ in range(reps):
        draw = rng.choices(pairs, k=len(pairs))
        k = fn([x for x, _ in draw], [y for _, y in draw])
        if k is not None:
            ks.append(k)
    ks.sort()
    return {
        "n": len(pairs),
        "kappa": fn([x for x, _ in pairs], [y for _, y in pairs]),
        "low": round(_percentile(ks, 0.025), 3),
        "high": round(_percentile(ks, 0.975), 3),
    }


def binary_agreement(ruler, hand):
    """Ruler (True/False/None) against hand labels (True/False): counts, accuracy and kappa.

    None from the ruler (it found no kind in the agent's ask, so the ticket is not scored) is counted apart.
    precision = of the drafts the ruler calls right, the share a person calls right;
    recall    = of the drafts a person calls right, the share the ruler also calls right.
    """
    scored = [(r, h) for r, h in zip(ruler, hand, strict=True) if r is not None]
    tp = sum(1 for r, h in scored if r and h)
    fp = sum(1 for r, h in scored if r and not h)
    fn = sum(1 for r, h in scored if not r and h)
    tn = sum(1 for r, h in scored if not r and not h)
    n = len(scored)
    kap = bootstrap_kappa([r for r, _ in scored], [h for _, h in scored])
    return {
        "items": len(ruler),
        "not_scored_by_ruler": len(ruler) - n,
        "true_pos": tp,
        "false_pos": fp,
        "false_neg": fn,
        "true_neg": tn,
        "accuracy": share(tp + tn, n),
        "precision": share(tp, tp + fp),
        "recall": share(tp, tp + fn),
        "kappa": kap,
        "hand_right_pct": share(sum(1 for h in hand if h), len(hand)),
        "ruler_right_pct_of_all": share(tp + fp, len(ruler)),
    }


# ---------------------------------------------------------------- overlap with the agent's message
def _char_ngrams(text, n):
    s = re.sub(r"\s+", "", text)
    return Counter(s[i : i + n] for i in range(len(s) - n + 1))


def _word_ngrams(text, n):
    w = text.split()
    return Counter(tuple(w[i : i + n]) for i in range(len(w) - n + 1))


def chrf(hyp, ref, char_order=6, word_order=0, beta=2.0):
    """Return chrF (Popovic 2015), 0 to 100: F-beta of character n-gram precision and recall, n = 1..6.

    Spaces are removed before the character n-grams (as sacrebleu does). beta = 2 weighs recall twice as
    much as precision. word_order = 2 gives chrF++ (word unigrams and bigrams added).
    For each order: P_n = matched / hyp n-grams, R_n = matched / ref n-grams (clipped counts);
    P, R = means over the orders; chrF = (1 + beta^2) P R / (beta^2 P + R).
    """
    hyp, ref = (hyp or "").strip(), (ref or "").strip()
    if not hyp or not ref:
        return 0.0
    precs, recs = [], []
    orders = [(_char_ngrams, n) for n in range(1, char_order + 1)]
    orders += [(_word_ngrams, n) for n in range(1, word_order + 1)]
    for fn, n in orders:
        h, r = fn(hyp, n), fn(ref, n)
        if not h or not r:
            continue
        match = sum((h & r).values())
        precs.append(match / sum(h.values()))
        recs.append(match / sum(r.values()))
    if not precs:
        return 0.0
    p, r = sum(precs) / len(precs), sum(recs) / len(recs)
    if p + r == 0:
        return 0.0
    b2 = beta * beta
    return round(100 * (1 + b2) * p * r / (b2 * p + r), 1)


def rouge_l(hyp, ref):
    """ROUGE-L F1, 0 to 100: longest common word subsequence of the two texts (lower case).

    P = LCS / hyp words, R = LCS / ref words, F1 = 2PR / (P + R). Word order matters, synonyms do not.
    """
    h = re.findall(r"[a-z0-9]+", (hyp or "").lower())
    r = re.findall(r"[a-z0-9]+", (ref or "").lower())
    if not h or not r:
        return 0.0
    prev = [0] * (len(r) + 1)
    for x in h:
        cur = [0]
        for j, y in enumerate(r, start=1):
            cur.append(prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1]))
        prev = cur
    lcs = prev[-1]
    if not lcs:
        return 0.0
    p, rc = lcs / len(h), lcs / len(r)
    return round(100 * 2 * p * rc / (p + rc), 1)


# ---------------------------------------------------------------- error analysis
PROBLEM_GROUPS = [
    ("made-up placeholder", r"marker|placeholder"),
    ("blocked word", r"word not allowed|forbidden|blocked"),
    ("cut off", r"cut off|truncat"),
    ("invented value", r"invented"),
    ("no answer", r"no draft|not available|empty|no answer|timeout|failed"),
    ("too long", r"too long|over 3|60 words"),
    ("not English", r"english|language"),
]


def problem_group(problem):
    """The error group of one safety-check problem string ("other" when no group fits)."""
    low = (problem or "").lower()
    for name, pattern in PROBLEM_GROUPS:
        if re.search(pattern, low):
            return name
    return "other"


def error_analysis(contestant_summary):
    """Why drafts fail, from one contestant row of a results file (counts only).

    problem_kinds holds the top 5 problem kinds of the run; one draft can hold several problems, so the
    group counts can add up to more than the failed drafts (fallback_n).
    """
    n = contestant_summary["N"]
    failed = contestant_summary.get("fallback_n", 0)
    groups = Counter()
    for kind, count in (contestant_summary.get("problem_kinds") or {}).items():
        groups[problem_group(kind)] += count
    return {
        "N": n,
        "failed_drafts": share(failed, n),
        "groups": {g: share(c, n) for g, c in groups.most_common()},
        "problem_mentions": sum(groups.values()),
    }
