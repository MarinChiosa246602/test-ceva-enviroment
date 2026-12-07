"""Tests for the F1 scoring and the API-only read of the results page (made-up data only)."""

import pandas as pd
import pytest

from ceva_helper.apps import sim_live, sim_scores


def test_score_level_matches_hand_computed_f1_and_per_class():
    truth = pd.Series(["A"] * 4 + ["B"] * 4 + ["C"] * 2, dtype="string")
    pred = pd.Series(["A", "A", "A", None, "B", "B", "A", None, "C", "B"], dtype="string")
    numbers, per_class = sim_scores.score_level(truth, pred)
    assert numbers["n_covered"] == 8
    assert numbers["coverage"] == pytest.approx(0.8)
    assert numbers["micro_f1"] == pytest.approx(0.75)
    assert numbers["micro_f1_incl_abstain"] == pytest.approx(2 / 3, abs=1e-4)

    by_class = {row["class_name"]: row for row in per_class}
    assert set(by_class) == {"A", "B", "C"}
    assert by_class["A"]["precision"] == pytest.approx(0.75)
    assert by_class["A"]["recall"] == pytest.approx(0.75)
    assert by_class["B"]["precision"] == pytest.approx(2 / 3)
    assert by_class["B"]["recall"] == pytest.approx(0.5)
    assert by_class["B"]["f1"] == pytest.approx(4 / 7)
    assert by_class["C"]["precision"] == pytest.approx(1.0)
    assert by_class["C"]["recall"] == pytest.approx(0.5)
    assert [by_class[c]["support"] for c in ("A", "B", "C")] == [4, 4, 2]


def test_score_level_all_empty_predictions():
    truth = pd.Series(["A", "B"], dtype="string")
    pred = pd.Series([None, None], dtype="string")
    numbers, _ = sim_scores.score_level(truth, pred)
    assert numbers["coverage"] == 0.0
    assert pd.isna(numbers["micro_f1"])
    assert numbers["micro_f1_incl_abstain"] == 0.0


def test_normalize_labels_matches_saved_casing_and_collapses_spaces():
    frame = pd.DataFrame(
        {
            "truth_category": ["Cat  A", None],
            "truth_subcategory": ["Sub A", None],
            "pred_category": ["cat a", "Cat A"],
            "pred_subcategory": ["  sub a ", ""],
        }
    )
    normed = sim_scores.normalize_labels(frame)
    assert normed.loc[0, "truth_category"] == "Cat A"
    assert normed.loc[0, "pred_category"] == "Cat A"
    assert normed.loc[0, "pred_subcategory"] == "Sub A"
    assert pd.isna(normed.loc[1, "truth_category"])
    assert pd.isna(normed.loc[1, "pred_subcategory"])


def test_score_predictions_covers_all_tickets_and_scores_the_saved_ones():
    frame = pd.DataFrame(
        {
            "truth_category": ["Cat A", "Cat B", None],
            "truth_subcategory": ["Sub A", "Sub B", None],
            "pred_category": ["cat a", None, "Cat A"],
            "pred_subcategory": ["Sub A", "Sub A", "Sub A"],
        }
    )
    n_scored, levels = sim_scores.score_predictions(frame)
    assert n_scored == 2
    assert levels["category"]["coverage"] == pytest.approx(2 / 3)
    assert levels["category"]["numbers"]["micro_f1"] == pytest.approx(1.0)
    assert levels["subcategory"]["coverage"] == pytest.approx(1.0)
    assert levels["subcategory"]["numbers"]["micro_f1"] == pytest.approx(0.5)
    assert levels["category"]["n_saved"] == 2
    assert levels["category"]["proposed"] == [{"class_name": "Cat A", "proposed": 2}]


def test_a_level_is_scored_on_its_own_saved_labels():
    frame = pd.DataFrame(
        {
            "truth_category": ["Cat A", "Cat B"],
            "truth_subcategory": [None, None],
            "pred_category": ["Cat A", "Cat A"],
            "pred_subcategory": ["Sub A", "Sub A"],
        }
    )
    n_both, levels = sim_scores.score_predictions(frame)
    assert n_both == 0
    assert levels["category"]["numbers"]["micro_f1"] == pytest.approx(0.5)
    assert levels["subcategory"]["numbers"] is None
    assert levels["subcategory"]["classes"] == []
    assert levels["subcategory"]["proposed"] == [{"class_name": "Sub A", "proposed": 2}]


def test_live_read_on_the_fake_topdesk_keeps_only_scores_and_counts(keep_process_state):
    state = sim_live.read(
        base="", user="", token="", text_mode="live", use_fake=True, date_from=None, date_to=None
    )
    assert state["fake"] is True
    assert state["calls"] > 0
    res = state["res"]
    assert res["n_unseen"] > 0
    assert list(res["methods"]) == [sim_live.METHOD]
    assert set(res["methods"][sim_live.METHOD]["levels"]) == {"category", "subcategory"}
    # counts and scores only: no ticket number and no text is kept
    assert {"field", "tickets", "proposed", "right", "wrong", "empty"} <= set(state["counts"][0])
    assert "cards" not in state
    assert set(state["tickets"].columns) == {  # labels and the creation day: no number, no text
        "truth_category",
        "truth_subcategory",
        "pred_category",
        "pred_subcategory",
        "created",
    }
    assert {row["field"] for row in state["shapes"]} >= {"Category", "Subcategory"}
    assert state["created"][0] <= state["created"][1]
