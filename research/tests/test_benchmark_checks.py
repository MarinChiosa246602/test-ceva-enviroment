"""Tests of the extra benchmark checks (research/benchmark_messages/benchmark_checks.py, run_extra_checks.py).

Made-up data only, no Ollama: per-ticket rows and ratings are written to a temporary folder.
"""

import csv
import json
import math
from pathlib import Path

import pytest

# the benchmark files: research/benchmark_messages is on the pytest pythonpath (pyproject.toml)
import benchmark_checks as ck
import run_extra_checks as run_checks
import scores

HERE = Path(__file__).resolve().parents[1] / "benchmark_messages"
LABELS = HERE / "data" / "ruler_labels_made_up.json"


# ================================================================ one share with a range
def test_wilson_known_values():
    lo, hi = ck.wilson(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    lo, hi = ck.wilson(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.2775, abs=1e-3)  # never below 0
    assert ck.wilson(10, 10)[1] == 1.0
    assert ck.wilson(0, 0) == (None, None)


def test_share_and_count_from_pct():
    s = ck.share(107, 200)
    assert s["pct"] == 53.5 and s["low"] < 53.5 < s["high"] and s["k"] == 107
    assert ck.count_from_pct(53.5, 200) == 107
    assert ck.count_from_pct(69.2, 159) == 110
    assert ck.count_from_pct(None, 200) is None


def test_bootstrap_share_is_seeded_and_close_to_wilson():
    vals = [1] * 107 + [0] * 93
    a = ck.bootstrap_share(vals, reps=2000, seed=1)
    assert a == ck.bootstrap_share(vals, reps=2000, seed=1)
    w = ck.share(107, 200)
    assert abs(a["low"] - w["low"]) < 2 and abs(a["high"] - w["high"]) < 2
    assert ck.bootstrap_share([1, 1, None])["n"] == 2
    assert ck.bootstrap_share([])["pct"] is None


def test_bootstrap_diff_keeps_the_pairing():
    a = [1, 0, 1, 1, 0, 1, 0, 1]
    same = ck.bootstrap_diff(a, a)
    assert same["diff"] == 0 and same["low"] == 0 and same["high"] == 0
    better = ck.bootstrap_diff([1] * 40, [0] * 40)
    assert better["diff"] == 100.0 and better["low"] == 100.0


# ================================================================ McNemar
def test_paired_table_and_exact_mcnemar():
    t = ck.paired_table([1, 1, 0, 0, None], [1, 0, 1, 0, 1])
    assert t == {"both": 1, "only_a": 1, "only_b": 1, "neither": 1}
    assert ck.mcnemar_exact(0, 0) == 1.0
    assert ck.mcnemar_exact(10, 0) == pytest.approx(2 / 1024)
    assert ck.mcnemar_exact(3, 9) == ck.mcnemar_exact(9, 3)


def test_mcnemar_bounds_on_the_27_nov_counts():
    b = ck.mcnemar_bounds(107, 77, 200)  # ministral-3-14b+fix vs qwen3-4b+fix, right ask of all
    assert b["discordant_min"] == 30 and b["discordant_max"] == 184
    worst = 2 * sum(math.comb(184, i) for i in range(78)) / 2**184
    assert b["p_max"] == pytest.approx(worst, abs=1e-4)
    assert b["real_whatever_the_pairing"] is True
    same = ck.mcnemar_bounds(94, 94, 200)
    assert same["p_min"] == 1.0 and same["real_in_no_pairing"] is True


# ================================================================ agreement
def test_cohen_kappa():
    assert ck.cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == 1.0
    assert ck.cohen_kappa([1, 1, 0, 0], [1, 0, 1, 0]) == 0.0
    assert ck.cohen_kappa([1, None], [1, 0]) is None


def test_weighted_kappa_counts_near_misses_less():
    assert ck.weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0
    near = ck.weighted_kappa([1, 2, 3, 4, 5], [2, 2, 3, 4, 4])
    far = ck.weighted_kappa([1, 2, 3, 4, 5], [5, 4, 3, 2, 1])
    assert near > 0.5 > far and far < 0


def test_binary_agreement_counts():
    out = ck.binary_agreement([True, True, False, None, False], [True, False, True, True, False])
    assert (out["true_pos"], out["false_pos"], out["false_neg"], out["true_neg"]) == (1, 1, 1, 1)
    assert out["not_scored_by_ruler"] == 1 and out["accuracy"]["pct"] == 50.0


# ================================================================ overlap
def test_chrf_and_rouge_l():
    ref = "Could you please count the stock of the code?"
    assert ck.chrf(ref, ref) == 100.0
    assert ck.chrf("", ref) == 0.0
    close = ck.chrf("Could you count the stock of the code?", ref)
    far = ck.chrf("Please send a picture of the pallet.", ref)
    assert close > far
    assert ck.rouge_l("a b c d", "a c d") == pytest.approx(85.7)
    assert ck.rouge_l("x y", "a b") == 0.0
    assert ck.chrf("count the stock", "count the stock", word_order=2) == 100.0


# ================================================================ error analysis
def test_problem_groups_and_error_analysis():
    assert ck.problem_group("markers the model made up") == "made-up placeholder"
    assert ck.problem_group("word not allowed") == "blocked word"
    assert ck.problem_group("the model's answer was cut off") == "cut off"
    assert ck.problem_group("something new") == "other"
    row = {
        "N": 200,
        "fallback_n": 38,
        "problem_kinds": {
            "word not allowed": 21,
            "markers the model made up": 11,
            "the model's answer was cut off": 6,
        },
    }
    e = ck.error_analysis(row)
    assert e["failed_drafts"]["k"] == 38 and e["problem_mentions"] == 38
    assert list(e["groups"]) == ["blocked word", "made-up placeholder", "cut off"]


# ================================================================ run_checks on the committed counts
def _summary(name="results_real_2026-11-27-fix.json"):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def test_ranges_bars_and_paired_bounds_from_counts():
    s = _summary()
    r = run_checks.ranges_of(s)
    assert r["ministral-3-14b+fix"]["right_ask_of_all"]["k"] == 107
    assert r["rules"]["right_ask_of_labelled"]["n"] == 159
    bars = run_checks.bars_of(s)
    assert bars["ministral-3-14b+fix"]["bar1_right_ask"]["needed"] == 65.0
    assert bars["ministral-3-14b+fix"]["bar1_right_ask"]["verdict"] == "fail"
    assert bars["qwen3-4b+fix"]["bar4_safe"]["verdict"] == "pass"
    pb = run_checks.paired_bounds_of(s)
    assert pb["qwen3-4b+fix vs ministral-3-14b+fix"]["right_ask_of_all"][
        "real_whatever_the_pairing"
    ]
    assert pb["rules vs ministral-3-14b+fix"]["right_ask_of_all"]["real_in_no_pairing"]


def test_ruler_check_on_the_made_up_labels():
    items = json.loads(LABELS.read_text(encoding="utf-8"))
    assert len(items) == 50 and len({it["id"] for it in items}) == 50
    kinds = set(scores.KIND_NAMES)
    assert all(it["hand_agent_kind"] in kinds for it in items)
    out = run_checks.ruler_check(items)
    d = out["right_ask_decision"]
    assert (
        d["true_pos"] + d["false_pos"] + d["false_neg"] + d["true_neg"] + d["not_scored_by_ruler"]
        == 50
    )
    assert 0 <= out["agent_main_kind_agreement"]["pct"] <= 100


# ================================================================ local per-ticket file and ratings (made-up)
def _write_per_ticket(path):
    fields = ["contestant", "id", "safe", "right", "at_human"]
    rows = []
    for i in range(40):
        tid = f"T{i:02d}"
        rows.append(
            {
                "contestant": "rules",
                "id": tid,
                "safe": "True",
                "right": str(i % 2 == 0),
                "at_human": str(i % 3 == 0),
            }
        )
        model_safe = i != 5
        rows.append(
            {
                "contestant": "model",
                "id": tid,
                "safe": str(model_safe),
                "right": str(i < 30) if model_safe else "",
                "at_human": str(i % 2 == 0) if model_safe else "",
            }
        )
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def test_per_ticket_check_uses_the_system_view(tmp_path):
    p = tmp_path / "per_ticket.csv"
    _write_per_ticket(p)
    out = run_checks.per_ticket_check(p, reps=200)
    assert out["tickets"] == 40
    # ticket T05 failed for the model and gets the rules row (T05 is odd: rules not right) -> 29 of 40
    assert out["contestants"]["model"]["right_ask_of_all"]["pct"] == pytest.approx(72.5)
    pair = out["pairs"]["rules vs model"]["right_ask_of_all"]
    assert pair["only_a"] + pair["only_b"] + pair["both"] + pair["neither"] == 40
    assert "T05" not in json.dumps(out)


def test_ratings_check(tmp_path):
    p = tmp_path / "ratings.csv"
    p.write_text(
        "item,marin,moali,judge\n"
        + "\n".join(f"D{i},{1 + i % 5},{1 + i % 5},{min(5, 2 + i % 5)}" for i in range(30))
        + "\n",
        encoding="utf-8",
    )
    out = run_checks.ratings_check(p)
    assert out["items"] == 30 and out["raters"] == 3
    assert out["pairs"]["marin vs moali"]["weighted_kappa"]["kappa"] == 1.0
    assert out["pairs"]["marin vs judge"]["within_one"]["pct"] == 100.0


def test_main_writes_counts_only(tmp_path):
    pt, rt = tmp_path / "per_ticket.csv", tmp_path / "ratings.csv"
    _write_per_ticket(pt)
    rt.write_text("item,a,b\nD1,4,5\nD2,3,3\nD3,2,1\n", encoding="utf-8")
    out = run_checks.main(
        [
            "--results-dir",
            str(tmp_path),
            "--date",
            "2000-01-01",
            "--reps",
            "200",
            "--per-ticket",
            str(pt),
            "--ratings",
            str(rt),
        ]
    )
    assert scores.summary_only(out)
    md = (tmp_path / "extra_checks_2000-01-01.md").read_text(encoding="utf-8")
    js = (tmp_path / "extra_checks_2000-01-01.json").read_text(encoding="utf-8")
    assert "McNemar" in md and "Wilson" in md and "chrF" in md.replace("chrf", "chrF")
    assert scores.privacy_problems(md) == [] and scores.privacy_problems(js) == []
    for it in json.loads(LABELS.read_text(encoding="utf-8")):
        assert it["draft_ask"] not in js
    assert "T05" not in js
