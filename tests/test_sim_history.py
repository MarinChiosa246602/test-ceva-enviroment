"""The live-API history of ceva-app: one run per full week, scores and monitoring from labels only."""

from ceva_helper.apps import sim_history


def test_every_full_week_is_one_run_with_its_scores_and_classes(weekly_tickets):
    runs, classes, monitoring, alerts = sim_history.api_history(weekly_tickets(), "2026-11-16")
    assert len(runs) == 6
    assert list(runs["run_date"]) == sorted(runs["run_date"])
    assert set(runs["n_tickets"]) == {28}
    assert runs["micro_f1_category"].between(0, 1).all()
    assert runs["coverage_category"].between(0, 1).all()
    assert runs["coverage_subcategory"].eq(0).all()  # nothing proposed: coverage 0, no F1 problem
    assert (runs["prompt_version"] == "2026-11-16").all()
    assert set(classes["run_id"]) <= set(runs["run_id"]) and set(classes["level"]) <= {
        "category",
        "subcategory",
    }
    assert {"tickets", "psi_category"} <= set(monitoring["signal_name"])
    assert set(alerts.columns) == set(sim_history.monitor.ALERT_COLUMNS)


def test_a_partial_week_at_either_end_is_left_out(weekly_tickets):
    runs, *_ = sim_history.api_history(weekly_tickets(days=17, start="2026-07-03"))  # Fri .. Sun
    assert list(runs["run_date"]) == ["2026-07-06", "2026-07-13"]


def test_one_full_week_gives_a_run_but_no_monitoring(weekly_tickets):
    runs, _, monitoring, alerts = sim_history.api_history(weekly_tickets(days=7))
    assert len(runs) == 1 and monitoring.empty and alerts.empty


def test_tickets_that_cover_no_full_week_give_no_history(weekly_tickets):
    assert sim_history.api_history(weekly_tickets(days=5)) is None
    assert sim_history.api_history(weekly_tickets().iloc[0:0]) is None
