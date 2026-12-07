"""The "Evaluation history and monitoring" page of ceva-app, on the live tickets of the TOPdesk API.

It draws the dashboard of research/evaluation/eval_dashboard.py (Trend and coverage, Per class,
Monitoring, Run history) for the tickets read through the API (the same read as the page "Results
on unseen tickets", kept in memory): every full week is one run scored with the rules, and the
Category mix and volume of the weeks are monitored. Nothing is saved, no made-up or recorded
history is shown, and nothing keeps a ticket number or text.
"""

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from ceva_helper.apps import sim_live
from ceva_helper.apps.sim_scores import LEVELS, score_predictions
from ceva_helper.commands import monitor
from ceva_helper.topdesk import live_scores

EVALUATION = Path(__file__).resolve().parents[3] / "research" / "evaluation"
LABELS = [f"{kind}_{level}" for kind in ("truth", "pred") for level in LEVELS]


def api_history(tickets: pd.DataFrame, rules_made_on: str = "") -> tuple | None:
    """Runs, class scores and monitoring of the API tickets, one run per full week.

    Args:
        tickets: one row per ticket with created (YYYY-MM-DD) and the four label columns
            truth_/pred_ category/subcategory (NA where empty); no number, no text.
        rules_made_on: the build date of the rules file, shown as the rules version.

    Returns:
        (runs, classes, monitoring, alerts) in the layout of the history files, or None when
        the tickets cover no full week. The monitoring frames are empty with fewer than two full
        weeks: the first half of the weeks is then the reference the others are compared with.
    """
    frame = tickets.assign(created=pd.to_datetime(tickets["created"], errors="coerce"))
    frame = frame.dropna(subset=["created"]).reset_index(drop=True)
    if frame.empty:
        return None
    first, last = frame["created"].min(), frame["created"].max() + pd.Timedelta(days=1)
    try:
        weeks, _ = monitor.full_periods(frame["created"], (first, last))
    except monitor.MonitorError:  # not one full week of tickets
        return None
    frame["week"] = monitor.period_start(frame["created"])
    version = f"API tickets, {first.date()} to {(last - pd.Timedelta(days=1)).date()}"

    runs, classes = [], []
    for week in weeks:
        day = str(week.date())
        rows = frame[frame["week"] == week]
        n_both, levels = score_predictions(rows[LABELS])
        run = {
            "run_id": f"api_{day}",
            "run_date": day,
            "method": "rules",
            "model_version": "none (API only)",
            "prompt_version": rules_made_on or "rules file",
            "test_set_version": version,
            "n_tickets": len(rows),
            "git_commit": "api",
            "notes": f"Live from the TOPdesk API, week of {day}; not saved",
        }
        for level, found in levels.items():
            numbers = found["numbers"] or {}
            filled = int(rows[f"pred_{level}"].notna().sum())
            run[f"n_covered_{level}"] = filled
            run[f"coverage_{level}"] = found["coverage"]
            run[f"micro_f1_{level}"] = numbers.get("micro_f1", float("nan"))
            run[f"micro_f1_{level}_incl_abstain"] = numbers.get(
                "micro_f1_incl_abstain", float("nan")
            )
            classes += [
                {"run_id": run["run_id"], "level": level, **row} for row in found["classes"]
            ]
        runs.append(run)
    runs_frame = pd.DataFrame(runs)
    class_columns = ["run_id", "level", "class_name", "precision", "recall", "f1", "support"]
    classes_frame = pd.DataFrame(classes, columns=class_columns)

    signals, alerts = pd.DataFrame(), pd.DataFrame()
    if len(weeks) >= 2:
        n_reference = (len(weeks) + 1) // 2
        view = pd.DataFrame(
            {
                "created": frame["created"],
                "category": frame["truth_category"].astype(object),
                "unknown_type": False,
            }
        )
        reference = (weeks[0], monitor.period_end(weeks[n_reference - 1]))
        rows, flags = monitor.monitor(
            view, reference=reference, ran_on=date.today().isoformat(), start=weeks[0]
        )
        signals = pd.DataFrame(rows, columns=monitor.MONITORING_COLUMNS)
        alerts = pd.DataFrame(flags, columns=monitor.ALERT_COLUMNS)
    return runs_frame, classes_frame, signals, alerts


def _rules_made_on() -> str:
    try:
        return str(live_scores.load_rules_only()[2].get("made_on") or "")
    except Exception:  # a missing rules file is reported when the tickets are read
        return ""


def show_api_history(dashboard, inputs: dict) -> None:
    """The history of the tickets read through the API (connect form, then the dashboard)."""
    sim_live.sidebar(inputs)
    state = st.session_state.get(f"{sim_live.KEY}result")
    if not state:
        st.title("Model evaluation: live from the TOPdesk API")
        st.info(
            "Fill in the sidebar and press *Read the tickets*. The tickets read on the page "
            "*Results on unseen tickets* are used here too.",
            icon=":material/info:",
        )
        return
    history = api_history(state["tickets"], _rules_made_on()) if len(state["tickets"]) else None
    if history is None:
        st.title("Model evaluation: live from the TOPdesk API")
        st.info(
            "The tickets read do not cover one full week (Monday to Sunday), so there is no "
            "weekly run yet. Read a longer period: set *Created from* earlier in the sidebar.",
            icon=":material/info:",
        )
        return
    if state["fake"]:
        st.warning(
            "**Made-up tickets from the fake TOPdesk (rehearsal). These are not real results.**",
            icon=":material/science:",
        )
    st.caption(
        f"{len(state['tickets'])} tickets read ({state['calls']} GET requests; at most "
        f"{live_scores.MAX_TICKETS}), grouped by the week they were created in. Each full "
        "week is one run of the rules; the first half of the weeks is the reference of the "
        "monitoring. Only scores and counts are kept, nothing is saved."
    )
    dashboard.main(page_config=False, live=False, frames=history)


def show_history(inputs: dict) -> None:
    """Draw the evaluation dashboard inside this page."""
    if not (EVALUATION / "eval_dashboard.py").is_file():
        st.info(
            "The evaluation dashboard lives in `research/evaluation/` of the repository and was "
            "not found next to this app.",
            icon=":material/folder_off:",
        )
        return
    if str(EVALUATION) not in sys.path:  # the research files import each other flat
        sys.path.insert(0, str(EVALUATION))
    import eval_dashboard

    show_api_history(eval_dashboard, inputs)
