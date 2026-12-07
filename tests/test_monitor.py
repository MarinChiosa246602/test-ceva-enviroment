"""ceva-monitor: the signals, the limits, the history files and the command, on made-up tickets only.

Every week below is made up: label names, counts and confidences drawn with a fixed seed. The
command test builds a tiny simulated TOPdesk in a temporary folder; nothing reads CEVA's data.
"""

import csv
import sqlite3

import numpy as np
import pandas as pd
import pytest

from ceva_helper.commands import monitor as m

SHARES = {"Stock": 0.40, "Inbound": 0.35, "Returns": 0.15, "Other": 0.10}
REFERENCE = (pd.Timestamp("2026-07-06"), pd.Timestamp("2026-08-31"))  # 8 full weeks


def week(rng, monday, n=400, shares=None, conf=0.92, unknown=0.0, sent=0.03):
    """Made-up tickets (n) in the week of monday (category, confidence, sent to the agent)."""
    shares = shares or SHARES
    names = list(shares)
    p = np.array([shares[c] for c in names])
    return pd.DataFrame(
        {
            "created": pd.Timestamp(monday) + pd.to_timedelta(rng.integers(0, 7 * 24, n), unit="h"),
            "category": rng.choice(names, size=n, p=p / p.sum()),
            "unknown_type": rng.random(n) < unknown,
            "confidence": np.clip(rng.normal(conf, 0.05, n), 0, 1),
            "sent_to_agent": rng.random(n) < sent,
        }
    )


def stream(changed=None, **change):
    """12 weeks from 6 Jul 2026; the weeks in changed (indexes) get the changed settings."""
    rng = np.random.default_rng(3)
    frames = []
    for i in range(12):
        monday = pd.Timestamp("2026-07-06") + pd.Timedelta(weeks=i)
        frames.append(week(rng, monday, **(change if changed and i in changed else {})))
    view = pd.concat(frames, ignore_index=True)
    view["above"] = view["confidence"] >= 0.85
    return view


def alerts_of(view, **kw):
    _, alerts = m.monitor(view, reference=REFERENCE, line=0.85, ran_on="2026-12-03", **kw)
    return alerts


def levels(alerts, signal):
    return {(a["run_date"], a["level"]) for a in alerts if a["signal_name"] == signal}


# ---------------------------------------------------------------- the signals and the limits
def test_a_stable_stream_gives_no_alert_and_at_most_a_rare_warning():
    alerts = alerts_of(stream())
    assert [a for a in alerts if a["level"] == "alert"] == []
    # a warning sits at about 2 standard errors, so noise gives one now and then (here 1 of 48)
    assert len(alerts) <= 2


def test_shifting_one_category_fires_the_share_and_psi_alerts():
    shifted = {"Stock": 0.20, "Inbound": 0.30, "Returns": 0.40, "Other": 0.10}
    alerts = alerts_of(stream(changed={10, 11}, shares=shifted))
    assert levels(alerts, "share: Returns") == {("2026-09-14", "alert"), ("2026-09-21", "alert")}
    assert {lvl for _, lvl in levels(alerts, "psi_category")} == {"alert"}
    # only the shifted weeks fire, and every alert names an owner and an action
    assert {a["run_date"] for a in alerts} == {"2026-09-14", "2026-09-21"}
    assert all(a["owner"] and a["action"] for a in alerts)


def test_a_drop_in_confidence_fires_the_model_alerts():
    view = stream(changed={11}, conf=0.80, sent=0.20)
    view["above"] = view["confidence"] >= 0.85
    alerts = alerts_of(view)
    for signal in ("mean_confidence", "share_above_threshold", "share_sent_to_agent"):
        assert levels(alerts, signal) == {("2026-09-21", "alert")}, signal
    assert {a["owner"] for a in alerts} == {m.MODEL_OWNER}


def test_a_new_type_line_or_category_counts_as_unseen():
    alerts = alerts_of(stream(changed={11}, unknown=0.15))
    assert levels(alerts, "share_other_or_unseen") == {("2026-09-21", "alert")}
    assert {a["owner"] for a in alerts if a["signal_name"] == "share_other_or_unseen"} == {
        m.TEAM_LEAD
    }
    # a Category the reference never had is unseen too, and the PSI stays a finite number
    new = {**SHARES, "Brand new label": 0.15}
    signals, alerts = m.monitor(stream(changed={11}, shares=new), reference=REFERENCE)
    psi = [float(r["value"]) for r in signals if r["signal_name"] == "psi_category"]
    assert np.isfinite(psi).all()
    assert levels(alerts, "share_other_or_unseen") == {("2026-09-21", "alert")}


def test_a_volume_spike_fires_for_the_team_lead():
    alerts = alerts_of(stream(changed={11}, n=1000))
    assert levels(alerts, "tickets") == {("2026-09-21", "alert")}
    assert {a["owner"] for a in alerts if a["signal_name"] == "tickets"} == {m.TEAM_LEAD}


def test_a_week_with_too_few_tickets_is_recorded_but_not_checked():
    shifted = {"Stock": 0.05, "Inbound": 0.05, "Returns": 0.85, "Other": 0.05}
    alerts = alerts_of(stream(changed={11}, n=40, shares=shifted))
    small_week = [(a["signal_name"], a["level"]) for a in alerts if a["run_date"] == "2026-09-21"]
    assert small_week == [("tickets", "info")]


def test_the_psi_is_zero_for_the_same_mix_and_grows_with_the_shift():
    assert m.psi(SHARES, SHARES) == pytest.approx(0.0, abs=1e-9)
    small = m.psi(SHARES, {"Stock": 0.35, "Inbound": 0.35, "Returns": 0.20, "Other": 0.10})
    big = m.psi(SHARES, {"Stock": 0.10, "Inbound": 0.35, "Returns": 0.45, "Other": 0.10})
    assert 0 < small < 0.10 < 0.25 < big


def test_without_a_model_the_confidence_signals_are_left_out_not_zero():
    view = stream().drop(columns=["confidence", "above", "sent_to_agent"])
    signals, _ = m.monitor(view, reference=REFERENCE)
    names = {r["signal_name"] for r in signals}
    assert "mean_confidence" not in names and "threshold_category" not in names
    assert {"tickets", "psi_category", "share: Returns", "share_other_or_unseen"} <= names


def test_only_full_weeks_are_reported_and_dated_on_their_monday():
    view = stream()
    view = view[view["created"] < "2026-09-24"]  # the last week stops on Wednesday
    signals, _ = m.monitor(view, reference=REFERENCE)
    days = sorted({r["run_date"] for r in signals})
    assert days[0] == "2026-07-06" and days[-1] == "2026-09-14"
    assert all(pd.Timestamp(d).weekday() == 0 for d in days)


def test_a_new_97_percent_line_is_flagged_once_as_info():
    alerts = alerts_of(stream(), last_line=0.80)
    flagged = [a for a in alerts if a["signal_name"] == "threshold_category"]
    assert len(flagged) == 1 and flagged[0]["level"] == "info"


def test_a_reference_without_a_full_week_is_refused():
    with pytest.raises(m.MonitorError, match="reference"):
        m.monitor(stream(), reference=(pd.Timestamp("2025-01-01"), pd.Timestamp("2025-01-05")))


# ---------------------------------------------------------------- the history files
def test_recording_twice_never_doubles_a_week(tmp_path):
    signals, alerts = m.monitor(stream(changed={11}, n=1000), reference=REFERENCE, line=0.85)
    new_signals, new_alerts = m.record(tmp_path, signals, alerts)
    assert new_signals and new_alerts
    again = m.record(tmp_path, signals, alerts)
    assert again == ([], [])
    with (tmp_path / "monitoring.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(signals)
    assert list(rows[0]) == m.MONITORING_COLUMNS
    assert m.recorded(tmp_path) == ({r["run_date"] for r in signals}, 0.85)


def test_a_history_file_with_other_columns_is_refused(tmp_path):
    (tmp_path / "monitoring.csv").write_text("run_id,value\n", encoding="utf-8")
    with pytest.raises(m.MonitorError, match="documented columns"):
        m.record(tmp_path, [], [])


# ---------------------------------------------------------------- the command, end to end
def made_up_folder(path, returns_from=None):
    """A tiny simulated TOPdesk: 12 weeks x 200 made-up tickets, bol-form emails, no rules learned."""
    rng = np.random.default_rng(5)
    rows = []
    for i in range(12):
        monday = pd.Timestamp("2026-07-06") + pd.Timedelta(weeks=i)
        shares = SHARES
        if returns_from is not None and i >= returns_from:
            shares = {"Stock": 0.15, "Inbound": 0.20, "Returns": 0.55, "Other": 0.10}
        for j, cat in enumerate(rng.choice(list(shares), 200, p=list(shares.values()))):
            created = monday + pd.Timedelta(hours=int(rng.integers(0, 7 * 24)))
            rows.append(
                {
                    "Call Number": f"M{i:02d}{j:04d}",
                    "Date/time of creation": str(created),
                    "Category": cat,
                    "request": f"Van: PERSON_1\nOnderwerp: Input DC\n\nType verzoek: {cat}\n",
                }
            )
    path.mkdir(parents=True)
    with sqlite3.connect(path / "simulated_topdesk.sqlite") as db:
        pd.DataFrame(rows).to_sql("incidents", db, index=False)
    with sqlite3.connect(path / "helper_store.sqlite") as db:
        for name in ("category", "subcategory", "site"):
            pd.DataFrame({"key": [], "value": []}).to_sql(f"lookup_{name}", db, index=False)
        pd.DataFrame({"test_start": ["2026-07-06"]}).to_sql("settings", db, index=False)
    return path


def run(tmp_path, sim, *extra):
    return m.main(["--sim", str(sim), "--out-dir", str(tmp_path / "history"), *extra])


def test_the_command_is_quiet_on_a_stable_replay_and_alerts_on_a_shift(tmp_path, capsys):
    stable = made_up_folder(tmp_path / "stable")
    assert run(tmp_path / "a", stable) == 0
    shifted = made_up_folder(tmp_path / "shifted", returns_from=10)
    assert run(tmp_path / "b", shifted) == 2
    out = capsys.readouterr().out
    assert "ALERT 2026-09-14  share: Returns" in out
    assert "No confidence signals" in out  # no field model in this folder


def test_the_command_records_each_week_once_and_dry_run_writes_nothing(tmp_path):
    sim = made_up_folder(tmp_path / "sim")
    assert run(tmp_path, sim, "--dry-run") == 0
    assert not (tmp_path / "history").exists()
    run(tmp_path, sim)
    first = (tmp_path / "history" / "monitoring.csv").read_text(encoding="utf-8")
    run(tmp_path, sim)
    assert (tmp_path / "history" / "monitoring.csv").read_text(encoding="utf-8") == first
    assert (tmp_path / "history" / "monitoring_alerts.csv").exists()


def test_the_history_holds_no_ticket_text_or_call_number(tmp_path):
    sim = made_up_folder(tmp_path / "sim", returns_from=10)
    run(tmp_path, sim)
    for name in ("monitoring.csv", "monitoring_alerts.csv"):
        text = (tmp_path / "history" / name).read_text(encoding="utf-8")
        assert "Type verzoek" not in text and "PERSON_" not in text and "M00" not in text


def test_a_missing_simulated_topdesk_is_a_clear_error(tmp_path, capsys):
    assert run(tmp_path, tmp_path / "nothing here") == 1
    assert "run ceva-build first" in capsys.readouterr().err


# ---------------------------------------------------------------- the helper's part, with a stub model
class StubModel:
    """A field model that gives fixed guesses: no training, no Ollama."""

    has_meaning = False
    note = ""
    b = {"t_cat": 0.5}

    def __init__(self, guesses):
        """Keep the guesses."""
        self.guesses = guesses  # one (best Category, confidence) per email

    def guess_many(self, parts, forms):
        """The fixed guesses, in the columns of FieldModel.guess_many."""
        assert len(parts) == len(self.guesses)
        return pd.DataFrame(
            [
                {
                    "best_cat": cat,
                    "best_sub": None,
                    "conf_cat": conf,
                    "conf_sub": 0.0,
                    "fill_cat": cat if conf >= 0.5 else None,
                    "fill_sub": None,
                }
                for cat, conf in self.guesses
            ]
        )


def test_helper_view_counts_above_the_line_and_sent_to_the_agent():
    email = "Van: PERSON_1\nOnderwerp: Input DC\n\nType verzoek: {}\n"
    tickets = pd.DataFrame(
        {
            "created": pd.to_datetime(["2026-07-06"] * 3),
            "Category": ["Returns"] * 3,
            "request": [email.format("Retouren"), email.format("Retouren"), email.format("Iets")],
        }
    )
    lookups = {"category": {"retouren": "Returns"}, "subcategory": {}, "site": {}}
    model = StubModel([("Returns", 0.9), ("Stock", 0.9), ("Stock", 0.3)])
    view, line = m.helper_view(tickets, lookups, model)
    assert line == 0.5
    # 1. rule and model agree: filled. 2. they disagree: the agent chooses.
    # 3. no rule and the model is below its line: left empty for the agent.
    assert view["above"].tolist() == [True, True, False]
    assert view["sent_to_agent"].tolist() == [False, True, True]
    assert view["confidence"].tolist() == [0.9, 0.9, 0.3]


def test_made_up_data_never_goes_into_the_default_history(tmp_path, monkeypatch, capsys):
    sim = made_up_folder(tmp_path / "sim")
    with sqlite3.connect(sim / "simulated_topdesk.sqlite") as db:
        db.execute("""UPDATE incidents SET "Call Number" = 'M0000 ' || "Call Number" """)
    monkeypatch.setattr(m, "default_out_dir", lambda: tmp_path / "real history")
    assert m.main(["--sim", str(sim)]) == 1
    assert "made-up data" in capsys.readouterr().err
    assert not (tmp_path / "real history").exists()


def test_a_second_run_only_sends_the_reference_and_new_weeks_through_the_helper(
    tmp_path, monkeypatch
):
    sim = made_up_folder(tmp_path / "sim")
    run(tmp_path, sim)
    seen = []
    real = m.helper_view
    monkeypatch.setattr(m, "helper_view", lambda t, *a: seen.append(len(t)) or real(t, *a))
    run(tmp_path, sim)
    assert seen == [8 * 200]  # the 8 reference weeks only: the 4 later weeks are recorded
