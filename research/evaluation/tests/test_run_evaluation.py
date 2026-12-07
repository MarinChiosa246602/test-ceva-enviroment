"""Tests of research/evaluation/run_evaluation.py on a tiny hand-made example (no client data).

The example, 10 tickets, classes A/B/C, None = the helper left the field empty:
    truth  A A A A    B B B B    C C
    pred   A A A None B B A None C B
Filled 8, right 6 (A 3, B 2, C 1). By hand:
    covered micro F1      6/8 = 0.75
    incl. abstain         P = 6/8, R = 6/10, F1 = 2PR/(P+R) = 0.6667   (NOT the share right, 0.6)
    A  P 3/4  R 3/4  F1 0.75   support 4
    B  P 2/3  R 2/4  F1 4/7    support 4
    C  P 1/1  R 1/2  F1 2/3    support 2
"""

import csv

import pandas as pd
import pytest

import run_evaluation as ev

TRUTH = ["A"] * 4 + ["B"] * 4 + ["C"] * 2
PRED = ["A", "A", "A", None, "B", "B", "A", None, "C", "B"]


def test_score_level_matches_the_hand_computed_numbers():
    numbers, per_class = ev.score_level(pd.Series(TRUTH), pd.Series(PRED, dtype="string"))
    assert numbers["n_covered"] == 8
    assert numbers["coverage"] == pytest.approx(0.8)
    assert numbers["micro_f1"] == pytest.approx(0.75)
    assert numbers["micro_f1_incl_abstain"] == pytest.approx(2 / 3, abs=1e-4)
    by_class = {r["class_name"]: r for r in per_class}
    assert set(by_class) == {"A", "B", "C"}  # the empty field is never a class
    assert by_class["A"]["precision"] == pytest.approx(0.75)
    assert by_class["A"]["recall"] == pytest.approx(0.75)
    assert by_class["B"]["precision"] == pytest.approx(2 / 3)
    assert by_class["B"]["recall"] == pytest.approx(0.5)
    assert by_class["B"]["f1"] == pytest.approx(4 / 7)
    assert by_class["C"]["precision"] == pytest.approx(1.0)
    assert by_class["C"]["recall"] == pytest.approx(0.5)
    assert [by_class[c]["support"] for c in "ABC"] == [4, 4, 2]


def test_incl_abstain_counts_empty_as_a_miss_not_as_a_wrong_answer():
    # pins the definition: if someone scores the empty field as a class, this becomes 0.6
    numbers, _ = ev.score_level(pd.Series(TRUTH), pd.Series(PRED, dtype="string"))
    assert numbers["micro_f1_incl_abstain"] != pytest.approx(0.6)


def test_nothing_filled_gives_no_covered_f1_and_zero_coverage():
    numbers, _ = ev.score_level(pd.Series(["A", "B"]), pd.Series([None, None], dtype="string"))
    assert numbers["coverage"] == 0
    assert pd.isna(numbers["micro_f1"])
    assert numbers["micro_f1_incl_abstain"] == 0


# Real CEVA label names (from research/ceva_glossary.py), made-up tickets.
CAT_A, CAT_B = "1. Voorraadcheck", "2. Receiving"
SUB_A, SUB_B = "Informatievoorziening", "Missende items"


def predictions(**overrides):
    rows = {
        "Call Number": ["M-0001", "M-0002", "M-0003", "M-0004"],
        "truth_category": [CAT_A, CAT_A, CAT_B, CAT_B],
        "truth_subcategory": [SUB_A, SUB_A, SUB_B, SUB_B],
        "pred_category": [CAT_A, "", CAT_B, CAT_A],
        "pred_subcategory": [SUB_A, "", "", SUB_B],
    }
    rows.update(overrides)
    return pd.DataFrame(rows)


VERSIONS = {"model_version": "m1", "prompt_version": "rules-1", "test_set_version": "t1"}


def record(out_dir, run_id="r1", versions=VERSIONS, preds=None):
    return ev.record_run(
        predictions() if preds is None else preds,
        method="generic",
        run_id=run_id,
        run_date="2026-12-02",
        versions=versions,
        thresholds={"category": 0.5, "subcategory": None},
        notes="test",
        commit="abc123",
        out_dir=out_dir,
    )


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_record_run_writes_one_run_row_and_the_class_rows(tmp_path):
    run = record(tmp_path)
    assert run["n_tickets"] == "4"
    assert run["coverage_category"] == "0.7500"
    assert run["micro_f1_category"] == "0.6667"  # 2 right of 3 filled
    assert run["coverage_subcategory"] == "0.5000"
    assert run["micro_f1_subcategory"] == "1.0000"
    assert run["threshold_subcategory"] == ""
    rows = read(tmp_path / "class_metrics.csv")
    assert {(r["level"], r["class_name"]) for r in rows} == {
        ("category", CAT_A),
        ("category", CAT_B),
        ("subcategory", SUB_A),
        ("subcategory", SUB_B),
    }
    assert list(read(tmp_path / "monitoring.csv")) == []  # header only, the M9 interface


def test_the_history_holds_no_ticket_ids(tmp_path):
    record(tmp_path)
    for name in ev.FILES:
        assert "M-000" not in (tmp_path / name).read_text(encoding="utf-8")


def test_history_is_append_only(tmp_path):
    record(tmp_path, run_id="r1")
    before = (tmp_path / "runs.csv").read_text(encoding="utf-8")
    record(tmp_path, run_id="r2")
    after = (tmp_path / "runs.csv").read_text(encoding="utf-8")
    assert after.startswith(before)
    assert [r["run_id"] for r in read(tmp_path / "runs.csv")] == ["r1", "r2"]


def test_duplicate_run_id_is_refused_and_nothing_is_written(tmp_path):
    record(tmp_path, run_id="r1")
    before = {n: (tmp_path / n).read_text(encoding="utf-8") for n in ev.FILES}
    with pytest.raises(ev.EvaluationError, match="already in runs.csv"):
        record(tmp_path, run_id="r1")
    assert {n: (tmp_path / n).read_text(encoding="utf-8") for n in ev.FILES} == before


@pytest.mark.parametrize("field", ev.VERSION_FIELDS)
@pytest.mark.parametrize("value", ["", "   ", None])
def test_empty_version_is_refused(tmp_path, field, value):
    with pytest.raises(ev.EvaluationError, match="versions"):
        record(tmp_path, versions={**VERSIONS, field: value})
    assert not (tmp_path / "runs.csv").exists()


def test_label_not_in_the_schema_is_refused(tmp_path):
    preds = predictions(pred_category=[CAT_A, "", CAT_B, "9. Made up"])
    with pytest.raises(ev.EvaluationError, match="9. Made up"):
        record(tmp_path, preds=preds)
    assert read(tmp_path / "runs.csv") == []


def test_labels_are_matched_without_case_or_spaces():
    preds = predictions(pred_category=[" 1. voorraadcheck ", "", CAT_B, CAT_A])
    numbers, _ = ev.evaluate(preds, "generic")
    assert numbers["micro_f1_category"] == pytest.approx(2 / 3)


def test_tickets_without_both_true_labels_are_left_out():
    preds = predictions(truth_subcategory=[SUB_A, "", SUB_B, SUB_B])
    numbers, _ = ev.evaluate(preds, "generic")
    assert numbers["n_tickets"] == 3


def test_missing_columns_for_the_method_are_refused():
    with pytest.raises(ev.EvaluationError, match="b_ensemble_category"):
        ev.evaluate(predictions(), "helper_ensemble")


def test_a_changed_header_is_refused(tmp_path):
    (tmp_path / "runs.csv").write_text("run_id,other\n", encoding="utf-8")
    with pytest.raises(ev.EvaluationError, match="documented columns"):
        record(tmp_path)


def test_the_monitor_writes_the_monitoring_file_this_runner_and_the_dashboard_read():
    from ceva_helper.commands import monitor

    assert monitor.MONITORING_COLUMNS == ev.MONITORING_COLUMNS
