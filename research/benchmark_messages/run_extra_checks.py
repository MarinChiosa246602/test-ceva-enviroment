"""Extra checks of the message benchmark: ranges, paired tests, ruler agreement, overlap scores, error analysis.

Explanation of every check: BENCHMARK_EXPLAINED.md. Functions: benchmark_checks.py. Nothing here calls a model.

RUN (from the top folder of the repository)
  counts-only checks on the committed results files + made-up checks (what is in the repo):
    uv run python research/benchmark_messages/run_extra_checks.py
  add the exact paired checks on the real per-ticket file (LOCAL ONLY, by the person who holds the data):
    uv run python research/benchmark_messages/run_extra_checks.py --per-ticket "<CEVA_DATA_DIR>/13 Message benchmark/real_2026-11-09/per_ticket.csv"
  the real ruler check, once 50 real drafts are hand-labelled in the format of data/ruler_labels_made_up.json
  (the labelled file stays on the laptop; only the counts are written):
    uv run python research/benchmark_messages/run_extra_checks.py --ruler-labels "<local file>.json"
  the people check (each of us rates the same drafts 1 to 5, blind; one column per rater, optional "judge"):
    uv run python research/benchmark_messages/run_extra_checks.py --ratings "<file>.csv"

OUTPUT
  extra_checks_<date>.json and .md next to this script: counts, percents and ranges only (checked by
  summary_only() and the privacy scan before writing). Ticket ids (Call Numbers) are never written.
"""

import argparse
import csv
import json
import statistics
from datetime import date
from itertools import combinations
from pathlib import Path

# benchmark_checks.py, contestants.py and scores.py are the files next to this one
import benchmark_checks as ck
from ceva_helper import draft as d
from contestants import rules_draft
from scores import (
    ask_kinds,
    ask_match,
    kind_words,
    main_kind,
    privacy_problems,
    reference_ask,
    summary_only,
)

HERE = Path(__file__).resolve().parent
DEFAULT_SUMMARIES = ["results_real_2026-11-09.json", "results_real_2026-11-27-fix.json"]
RULES = "rules"


# ---------------------------------------------------------------- A. counts-only checks on a results file
def ranges_of(summary):
    """Every main percent of a results file with its Wilson 95% range (system view, the bar numbers)."""
    out = {}
    for name, c in summary["contestants"].items():
        v = c["system_view"]
        n = c["N"]
        right_all = ck.count_from_pct(v["right_ask_of_all_pct"], n)
        right_lab = ck.count_from_pct(v["right_ask_of_labelled_pct"], v["labelled_n"])
        human = ck.count_from_pct(v["at_human_level_pct"], v["at_human_level_n"])
        judge45 = ck.count_from_pct(v["judge_4_or_5_pct"], v["judge_n"])
        out[name] = {
            "safe": ck.share(c["safe_n"], n),
            "right_ask_of_all": ck.share(right_all, n),
            "right_ask_of_labelled": ck.share(right_lab, v["labelled_n"]),
            "at_human_level": ck.share(human, v["at_human_level_n"]),
            "judge_4_or_5": ck.share(judge45, v["judge_n"]) if judge45 is not None else None,
            "invented_drafts": ck.share(v["invented_drafts"], n),
        }
    return out


def paired_bounds_of(summary, metrics=("right_ask_of_all", "at_human_level")):
    """McNemar p-value range for every pair of contestants, from the counts (same tickets, system view)."""
    rng = ranges_of(summary)
    out = {}
    for a, b in combinations(rng, 2):
        row = {}
        for m in metrics:
            sa, sb = rng[a][m], rng[b][m]
            if sa["n"] != sb["n"] or sa["k"] is None or sb["k"] is None:
                continue
            row[m] = ck.mcnemar_bounds(sa["k"], sb["k"], sa["n"])
        out[f"{a} vs {b}"] = row
    return out


def bars_of(summary):
    """The four bars of 8 Nov per contestant, with the range of each number (not only pass or fail)."""
    rng = ranges_of(summary)
    if RULES not in rng:
        return {}
    rules_right = rng[RULES]["right_ask_of_all"]["pct"]
    rules_human = rng[RULES]["at_human_level"]["pct"]
    out = {}
    for name, r in rng.items():
        if name in (RULES, "typical"):
            continue
        need1, need2 = round(rules_right + 10, 1), rules_human
        out[name] = {
            "bar1_right_ask": _bar(r["right_ask_of_all"], need1),
            "bar2_human_level": _bar(r["at_human_level"], need2),
            "bar3_invented_zero": r["invented_drafts"]["k"] == 0,
            "bar4_safe": _bar(r["safe"], 85.0),
        }
    return out


def _bar(s, need):
    """Return pass / fail, and whether the bar lies inside the 95% range (then the verdict could flip on new tickets)."""
    verdict = "pass" if s["pct"] >= need else "fail"
    inside = s["low"] <= need <= s["high"]
    return {
        "needed": need,
        "value": s["pct"],
        "low": s["low"],
        "high": s["high"],
        "verdict": verdict,
        "bar_inside_range": inside,
    }


def errors_of(summary):
    """Why drafts fail, per contestant that had failed drafts (counts only)."""
    return {
        name: ck.error_analysis(c)
        for name, c in summary["contestants"].items()
        if c.get("fallback_n")
    }


def judge_sanity(summary):
    """Counts that show how far the judge can be trusted, from the results file alone."""
    j = summary.get("judge") or {}
    means = {n: c["system_view"]["judge_mean"] for n, c in summary["contestants"].items()}
    ref = j.get("reference_mean")
    return {
        "judge_model": j.get("model"),
        "agents_own_messages_mean": ref,
        "contestants_scoring_above_the_agents": sorted(
            n for n, m in means.items() if m is not None and ref is not None and m > ref
        ),
        "judged_tickets": j.get("sample_tickets"),
    }


def meaning_sanity(summary):
    """How well the meaning lines separate: floor pairs that land above the human-pair median."""
    f = summary["floor_unrelated_pairs"]
    c = summary["ceiling_human_pairs"]
    return {
        "embedding_model": summary.get("embedding_model"),
        "ceiling_median": c["median"],
        "floor_median": f["median"],
        "gap_ceiling_minus_floor": round(c["median"] - f["median"], 3),
        "floor_pairs_above_ceiling_median": ck.share(
            f["floor_pairs_above_ceiling_median"], f["pairs"]
        ),
    }


# ---------------------------------------------------------------- B. made-up checks
def ruler_check(items):
    """The keyword ruler against hand labels (file format: data/ruler_labels_made_up.json).

    Two questions: (1) does the ruler find the agent's main kind of ask (hand_agent_kind)? (2) does its
    right-ask decision agree with a person's same-ask label (hand_same_ask)?
    """
    ruler_main = [main_kind(it["agent_ask"]) for it in items]
    hand_main = [it["hand_agent_kind"] for it in items]
    decisions = []
    for it in items:
        label = ask_kinds(it["agent_ask"])
        right, _ = ask_match(ask_kinds(it["draft_ask"]), label)
        decisions.append(right)
    hand_same = [bool(it["hand_same_ask"]) for it in items]
    return {
        "items": len(items),
        "agent_main_kind_agreement": ck.share(
            sum(1 for a, b in zip(ruler_main, hand_main, strict=True) if a == b), len(items)
        ),
        "agent_main_kind_kappa": ck.bootstrap_kappa(ruler_main, hand_main),
        "agent_ask_not_recognised": ck.share(ruler_main.count("other"), len(items)),
        "right_ask_decision": ck.binary_agreement(decisions, hand_same),
    }


def made_up_set_ruler(items):
    """The ruler on the agent message of the 8 made-up emails against their hand ask_kinds."""
    ok = 0
    for it in items:
        ask = reference_ask(d.mask(it["reference_1"])[0])[0]
        ok += main_kind(ask) == (it.get("ask_kinds") or ["other"])[0]
    return ck.share(ok, len(items))


def overlap_check(items):
    """Score the rules draft and the second human message against the first (chrF, ROUGE-L).

    Made-up set only.

    Text unit as in the benchmark: the ask only, markers replaced by kind words.
    """
    rows = {"rules": {"chrf": [], "rouge_l": []}, "human2": {"chrf": [], "rouge_l": []}}
    human_wins = 0
    for it in items:
        ref = kind_words(reference_ask(d.mask(it["reference_1"])[0])[0])
        rules = kind_words(rules_draft(it["email_body"], it["subcategory"])["raw"])
        h2 = (
            kind_words(reference_ask(d.mask(it["reference_2"])[0])[0])
            if it.get("reference_2")
            else ""
        )
        for name, hyp in (("rules", rules), ("human2", h2)):
            rows[name]["chrf"].append(ck.chrf(hyp, ref))
            rows[name]["rouge_l"].append(ck.rouge_l(hyp, ref))
        human_wins += rows["human2"]["chrf"][-1] > rows["rules"]["chrf"][-1]
    return {
        "items": len(items),
        **{
            name: {m: round(statistics.median(v), 1) for m, v in r.items()}
            for name, r in rows.items()
        },
        "human2_beats_rules_on_chrf": ck.share(human_wins, len(items)),
    }


def overlap_separates(items):
    """Measure whether word overlap tells a same-ask draft from a different-ask one (hand labels).

    The share of (same, different) pairs in which the same-ask draft has the higher score: 50% = no signal,
    100% = perfect (this is the AUC). Ties count half.
    """
    out = {}
    for name, fn in (("chrf", ck.chrf), ("rouge_l", ck.rouge_l)):
        same = [
            fn(kind_words(it["draft_ask"]), kind_words(it["agent_ask"]))
            for it in items
            if it["hand_same_ask"]
        ]
        diff = [
            fn(kind_words(it["draft_ask"]), kind_words(it["agent_ask"]))
            for it in items
            if not it["hand_same_ask"]
        ]
        if not same or not diff:
            continue
        wins = sum(1.0 if s > t else 0.5 if s == t else 0.0 for s in same for t in diff)
        out[name] = {
            "auc_pct": round(100 * wins / (len(same) * len(diff)), 1),
            "median_same_ask": round(statistics.median(same), 1),
            "median_different_ask": round(statistics.median(diff), 1),
            "n_same": len(same),
            "n_different": len(diff),
        }
    return out


# ---------------------------------------------------------------- C. local per-ticket checks (real data)
def _flag(v):
    """'True' / 'False' / '' from the csv to 1 / 0 / None."""
    v = (v or "").strip()
    return 1 if v == "True" else 0 if v == "False" else None


def per_ticket_check(path, reps=2000, seed=42):
    """Bootstrap ranges and exact paired tests from per_ticket.csv (LOCAL). Returns counts only, no ids."""
    with Path(path).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    by = {}
    for r in rows:
        by.setdefault(r["contestant"], {})[r["id"]] = r
    ids = sorted(by.get(RULES, {}))
    rules = by.get(RULES, {})

    def system(name, tid):  # a failed draft is replaced by the rules draft (as in scores.aggregate)
        r = by[name].get(tid)
        return r if r and r["safe"] == "True" else rules.get(tid, r)

    vectors = {}
    for name in by:
        sys_rows = [system(name, t) for t in ids]
        vectors[name] = {
            "right_ask_of_all": [1 if _flag(r["right"]) == 1 else 0 for r in sys_rows],
            "at_human_level": [_flag(r["at_human"]) for r in sys_rows],
        }
    out = {"tickets": len(ids), "contestants": {}, "pairs": {}}
    for name, v in vectors.items():
        out["contestants"][name] = {m: ck.bootstrap_share(x, reps, seed) for m, x in v.items()}
    for a, b in combinations(vectors, 2):
        row = {}
        for m in ("right_ask_of_all", "at_human_level"):
            t = ck.paired_table(vectors[a][m], vectors[b][m])
            row[m] = {
                **t,
                "mcnemar_p": round(ck.mcnemar_exact(t["only_a"], t["only_b"]), 4),
                "gap": ck.bootstrap_diff(vectors[a][m], vectors[b][m], reps, seed),
            }
        out["pairs"][f"{a} vs {b}"] = row
    return out


# ---------------------------------------------------------------- D. people check / second judge
def ratings_check(path):
    """Agreement of raters who scored the same drafts 1 to 5 (csv: item, one column per rater, optional judge)."""
    with Path(path).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    raters = [c for c in rows[0] if c != "item"]

    def col(c):
        return [int(r[c]) if r[c].strip() else None for r in rows]

    out = {"items": len(rows), "raters": len(raters), "pairs": {}}
    for a, b in combinations(raters, 2):
        x, y = col(a), col(b)
        both = [(p, q) for p, q in zip(x, y, strict=True) if p is not None and q is not None]
        out["pairs"][f"{a} vs {b}"] = {
            "n": len(both),
            "same_score": ck.share(sum(1 for p, q in both if p == q), len(both)),
            "within_one": ck.share(sum(1 for p, q in both if abs(p - q) <= 1), len(both)),
            "weighted_kappa": ck.bootstrap_kappa(x, y, weighted=True),
            "kappa_4_or_5": ck.bootstrap_kappa(
                [None if p is None else p >= 4 for p in x],
                [None if q is None else q >= 4 for q in y],
            ),
        }
    return out


# ---------------------------------------------------------------- run and write
def main(argv=None):
    """Run the checks and write extra_checks_<date>.json and .md (counts only)."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--summaries", nargs="*", default=DEFAULT_SUMMARIES)
    ap.add_argument("--made-up", default=str(HERE / "data" / "made_up_set.json"))
    ap.add_argument("--ruler-labels", default=str(HERE / "data" / "ruler_labels_made_up.json"))
    ap.add_argument("--per-ticket", default=None, help="LOCAL per_ticket.csv of a real run")
    ap.add_argument("--ratings", default=None, help="csv of 1-to-5 ratings by people and/or judges")
    ap.add_argument("--results-dir", default=str(HERE))
    ap.add_argument("--date", default=f"{date.today():%Y-%m-%d}")
    ap.add_argument("--reps", type=int, default=2000)
    a = ap.parse_args(argv)

    out = {"date": a.date, "runs": {}}
    for s_path in a.summaries:
        p = Path(s_path) if Path(s_path).is_absolute() else HERE / s_path
        s = json.loads(p.read_text(encoding="utf-8"))
        out["runs"][p.stem] = {
            "tickets": s["tickets"],
            "ranges": ranges_of(s),
            "paired_bounds": paired_bounds_of(s),
            "bars": bars_of(s),
            "errors": errors_of(s),
            "judge_sanity": judge_sanity(s),
            "meaning_sanity": meaning_sanity(s),
        }
    made_up = json.loads(Path(a.made_up).read_text(encoding="utf-8"))
    labels = json.loads(Path(a.ruler_labels).read_text(encoding="utf-8"))
    out["ruler"] = {
        "source": Path(a.ruler_labels).name,
        **ruler_check(labels),
        "made_up_set_main_kind_agreement": made_up_set_ruler(made_up),
    }
    out["overlap"] = {
        "made_up_set": overlap_check(made_up),
        "separates_same_ask": overlap_separates(labels),
    }
    if a.per_ticket:
        out["per_ticket"] = per_ticket_check(a.per_ticket, reps=a.reps)
    if a.ratings:
        out["ratings"] = ratings_check(a.ratings)

    summary_only(out)
    name = f"extra_checks_{a.date}"
    text = json.dumps(out, indent=2) + "\n"
    md = render_md(out)
    for label, content in (("json", text), ("md", md)):
        hits = privacy_problems(content)
        if hits:
            raise SystemExit(
                f"privacy scan found {len(hits)} match(es) in the {label} output: not written"
            )
    (Path(a.results_dir) / f"{name}.json").write_text(text, encoding="utf-8")
    (Path(a.results_dir) / f"{name}.md").write_text(md, encoding="utf-8")
    print(md)
    return out


def _r(s):
    """'53.5% (46.6 to 60.3; 107 of 200)' from a share dict."""
    if not s or s.get("pct") is None:
        return "-"
    return f"{s['pct']}% ({s['low']} to {s['high']}; {s['k']} of {s['n']})"


def _p(p):
    return "<0.0001" if p < 0.0001 else f"{p:.4f}"


def render_md(o):
    """The checks as Markdown: counts, percents and 95% ranges."""
    lines = [
        f"# Extra checks of the message benchmark, {o['date']}",
        "",
        "Counts, percents and 95% ranges only. Explanation of every check: "
        "[BENCHMARK_EXPLAINED.md](BENCHMARK_EXPLAINED.md).",
        "",
    ]
    for run, r in o["runs"].items():
        lines += [
            f"## {run} ({r['tickets']} tickets)",
            "",
            "### 1. Every percent with its Wilson 95% range (system view)",
            "",
            "| Contestant | Safe | Right ask of all | Right ask of labelled | At human level | Judge 4 or 5 |",
            "|---|---|---|---|---|---|",
        ]
        for name, x in r["ranges"].items():
            lines.append(
                f"| {name} | {_r(x['safe'])} | {_r(x['right_ask_of_all'])} | {_r(x['right_ask_of_labelled'])} | "
                f"{_r(x['at_human_level'])} | {_r(x['judge_4_or_5'])} |"
            )
        lines += [
            "",
            "### 2. Is one contestant really better? McNemar p-value range from the counts",
            "",
            "Only the counts left the laptop, so the per-ticket pairing is unknown. The p-value lies between "
            "p min (all disagreements one way) and p max (as many disagreements as the counts allow). "
            "**real** = p max < 0.05 (real whatever the pairing); **noise** = p min >= 0.05 (no pairing makes it real); "
            "**open** = depends on the pairing (run the exact test locally on per_ticket.csv).",
            "",
            "| Pair | Right ask gap (points) | p min to p max | Verdict | At human gap (points) | p min to p max | Verdict |",
            "|---|---|---|---|---|---|---|",
        ]
        for pair, row in r["paired_bounds"].items():
            cells = []
            for m in ("right_ask_of_all", "at_human_level"):
                b = row.get(m)
                if not b:
                    cells += ["-", "-", "-"]
                    continue
                verdict = (
                    "real"
                    if b["real_whatever_the_pairing"]
                    else "noise"
                    if b["real_in_no_pairing"]
                    else "open"
                )
                cells += [f"{b['gap_points']:+}", f"{_p(b['p_min'])} to {_p(b['p_max'])}", verdict]
            lines.append(f"| {pair} | " + " | ".join(cells) + " |")
        if r["bars"]:
            lines += [
                "",
                "### 3. The four bars of 8 Nov, with ranges",
                "",
                "| Model | Bar 1 right ask (needed) | Bar 2 human level (needed) | Bar 3 invented 0 | Bar 4 safe >= 85 |",
                "|---|---|---|---|---|",
            ]
            for name, b in r["bars"].items():

                def cell(x):
                    flag = ", bar inside range" if x["bar_inside_range"] else ""
                    return f"{x['verdict']}: {x['value']} ({x['low']} to {x['high']}) vs {x['needed']}{flag}"

                lines.append(
                    f"| {name} | {cell(b['bar1_right_ask'])} | {cell(b['bar2_human_level'])} | "
                    f"{'pass' if b['bar3_invented_zero'] else 'fail'} | {cell(b['bar4_safe'])} |"
                )
        if r["errors"]:
            lines += [
                "",
                "### 4. Why drafts fail (error analysis; % of all tickets)",
                "",
                "| Model | Failed drafts | Groups |",
                "|---|---|---|",
            ]
            for name, e in r["errors"].items():
                groups = "; ".join(f"{g}: {_r(s)}" for g, s in e["groups"].items())
                lines.append(f"| {name} | {_r(e['failed_drafts'])} | {groups} |")
        js, ms = r["judge_sanity"], r["meaning_sanity"]
        lines += [
            "",
            "### 5. Judge and meaning sanity",
            "",
            f"- Judge {js['judge_model']}: the agents' own messages score {js['agents_own_messages_mean']}; "
            f"contestants scoring above the agents: {', '.join(js['contestants_scoring_above_the_agents']) or 'none'}.",
            f"- Meaning ({ms['embedding_model']}): ceiling median {ms['ceiling_median']}, floor median "
            f"{ms['floor_median']}, gap {ms['gap_ceiling_minus_floor']}; unrelated pairs above the human median: "
            f"{_r(ms['floor_pairs_above_ceiling_median'])}.",
            "",
        ]
    ru = o["ruler"]
    rd = ru["right_ask_decision"]
    lines += [
        "## Keyword ruler against hand labels (made-up)",
        "",
        f"Source: {ru['source']} ({ru['items']} made-up agent asks and drafts). Phrasing and labels were written "
        "by us, knowing the keyword list, with hard cases on purpose: the counts show WHICH failure modes exist; "
        "the percents and ranges describe this chosen mix only, not the ruler's error rate on real tickets.",
        "",
        f"- Agent's main kind found by the ruler: {_r(ru['agent_main_kind_agreement'])}; kappa "
        f"{ru['agent_main_kind_kappa']['kappa']} ({ru['agent_main_kind_kappa']['low']} to {ru['agent_main_kind_kappa']['high']}); "
        f"agent ask not recognised: {_r(ru['agent_ask_not_recognised'])}.",
        f"- Right-ask decision vs a person: scored {rd['items'] - rd['not_scored_by_ruler']} of {rd['items']} "
        f"(not scored: {rd['not_scored_by_ruler']}); agreement {_r(rd['accuracy'])}; kappa {rd['kappa']['kappa']} "
        f"({rd['kappa']['low']} to {rd['kappa']['high']}).",
        f"- Ruler says right and a person agrees (precision): {_r(rd['precision'])}; a person says right and the ruler "
        f"agrees (recall): {_r(rd['recall'])}. True pos {rd['true_pos']}, false pos {rd['false_pos']}, "
        f"false neg {rd['false_neg']}, true neg {rd['true_neg']}.",
        f"- Right ask of all items: person {_r(rd['hand_right_pct'])}, ruler {_r(rd['ruler_right_pct_of_all'])}.",
        f"- The 8 made-up emails: ruler main kind equals the set's ask_kinds label on "
        f"{_r(ru['made_up_set_main_kind_agreement'])} (the labels came with the set and may follow the ruler: "
        "a consistency check, not evidence).",
        "",
    ]
    ov = o["overlap"]
    m = ov["made_up_set"]
    lines += [
        "## Word overlap next to meaning (made-up)",
        "",
        f"- Made-up set ({m['items']} emails), median against the first human message: rules chrF {m['rules']['chrf']}, "
        f"ROUGE-L {m['rules']['rouge_l']}; second human chrF {m['human2']['chrf']}, ROUGE-L {m['human2']['rouge_l']}; "
        f"second human above rules on chrF: {_r(m['human2_beats_rules_on_chrf'])}.",
    ]
    for name, s in ov["separates_same_ask"].items():
        lines.append(
            f"- Does {name} tell a same-ask draft from a different-ask draft? AUC {s['auc_pct']}% "
            f"(50% = no signal); median {s['median_same_ask']} same ask (n {s['n_same']}) vs "
            f"{s['median_different_ask']} different ask (n {s['n_different']})."
        )
    if "per_ticket" in o:
        pt = o["per_ticket"]
        lines += [
            "",
            f"## Exact paired checks on the per-ticket file ({pt['tickets']} tickets)",
            "",
            "| Contestant | Right ask of all (bootstrap) | At human level (bootstrap) |",
            "|---|---|---|",
        ]
        for name, x in pt["contestants"].items():
            lines.append(
                f"| {name} | {x['right_ask_of_all']['pct']}% ({x['right_ask_of_all']['low']} to {x['right_ask_of_all']['high']}) | "
                f"{x['at_human_level']['pct']}% ({x['at_human_level']['low']} to {x['at_human_level']['high']}) |"
            )
        lines += [
            "",
            "| Pair | Right ask: only A / only B, p, gap (range) | At human: only A / only B, p, gap (range) |",
            "|---|---|---|",
        ]
        for pair, row in pt["pairs"].items():
            cells = [
                f"{x['only_a']} / {x['only_b']}, p {_p(x['mcnemar_p'])}, {x['gap']['diff']:+} ({x['gap']['low']} to {x['gap']['high']})"
                for x in (row["right_ask_of_all"], row["at_human_level"])
            ]
            lines.append(f"| {pair} | {cells[0]} | {cells[1]} |")
    if "ratings" in o:
        rt = o["ratings"]
        lines += [
            "",
            f"## People check / second judge ({rt['items']} drafts, {rt['raters']} raters)",
            "",
            "| Pair | Same score | Within one | Weighted kappa (range) | Kappa on 4 or 5 (range) |",
            "|---|---|---|---|---|",
        ]
        for pair, x in rt["pairs"].items():
            wk, k45 = x["weighted_kappa"], x["kappa_4_or_5"]
            lines.append(
                f"| {pair} | {_r(x['same_score'])} | {_r(x['within_one'])} | {wk['kappa']} ({wk['low']} to {wk['high']}) | "
                f"{k45['kappa']} ({k45['low']} to {k45['high']}) |"
            )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
