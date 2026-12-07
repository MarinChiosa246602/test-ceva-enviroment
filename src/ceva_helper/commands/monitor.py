"""Watch the ticket stream for changes in categories, volumes and the helper's confidence (ceva-monitor).

WHY
  Categories and volumes change over time (a new bol template, a new label, the Q4 peak), and the
  helper can get worse without anyone seeing it, because a model that is less sure mostly leaves
  more fields empty instead of failing loudly. This command measures the stream per week, compares
  every week with a reference period and raises a flag when a limit is crossed.

WHAT IT MEASURES, per week (or month), on the tickets created in it
  tickets                      ticket volume
  tickets: <Category>          ticket volume per saved Category
  share: <Category>            share of each saved Category
  psi_category                 population stability index of the Category mix vs the reference
  share_above_threshold        share where the model's Category confidence is at or above its 97% line
  mean_confidence              average Category confidence of the model
  share_sent_to_agent          share where the helper did NOT fill the Category itself, so the agent
                               picks it (empty, or two choices when rule and model disagree)
  share_other_or_unseen        share in the catch-all Category ("6. Algemeen"), with a Category the
                               reference never had, or with a Type line that is not in the guideline
  threshold_category           the 97% line in use, so a retrain is not mistaken for drift
  Without a trained model (ceva-train) the three confidence signals are left out, never written as 0.

WHERE IT WRITES (the run history of the evaluation dashboard)
  monitoring.csv         run_id, run_date, signal_name, value  (run_date = first day of the week)
  monitoring_alerts.csv  every limit crossed: value, reference, change, level, owner and action
  Counts, shares and label names only: no ticket text, no Call Number, no EAN. A week that is
  already in monitoring.csv is skipped, so running the command again never doubles a week.
  Default folder: research/evaluation in the repository, else <CEVA_DATA_DIR>/14 Monitoring.

THE LIMITS AND WHO ACTS
  LIMITS and ACTIONS below; the reasons are in docs/handover/4_Monitoring.md.

RUN (after ceva-build on the newest export, and ceva-train)
  uv run ceva-monitor
  uv run ceva-monitor --reference-from 2026-07-01 --reference-weeks 8 --period week
Exit code 0: no alert. Exit code 2: at least one alert (so a scheduled task can notify someone).
"""

import argparse
import csv
import sqlite3
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ceva_helper.core.pipeline import classify, clean_email, propose_fields, read_form
from ceva_helper.core.settings import DATA_DIR, MADE_UP_DIR, PROJECT_DIR, SIM_DIR, TEST_START

# the same columns as research/evaluation/run_evaluation.py (a test checks they stay the same)
MONITORING_COLUMNS = ["run_id", "run_date", "signal_name", "value"]
ALERT_COLUMNS = [
    "run_id",
    "run_date",
    "signal_name",
    "value",
    "reference",
    "change",
    "level",
    "owner",
    "action",
]
NO_CATEGORY = "(no Category)"  # a ticket without a saved Category, counted as a class of its own
# the catch-all Category: CEVA's "6. Algemeen", and "Other" in the made-up data (lower case)
OTHER_CATEGORIES = {"6. algemeen", "other"}
EPS = 1e-4  # smoothing for an empty class in the PSI: a new Category gives a big PSI, not infinity

# Each limit: (warn, alert). The reasons are in docs/handover/4_Monitoring.md, section 3.
LIMITS = {
    # weeks with fewer tickets are recorded but not checked: one share is too noisy below this
    "min_tickets": 150,
    # population stability index of the Category mix: the usual 0.10 / 0.25 rule
    "psi": (0.10, 0.25),
    # change of one Category's share, in share points (0.05 = 5 percentage points), both ways
    "share_change": (0.05, 0.10),
    # tickets in the week divided by the reference average: below or above these ratios
    "volume_low": (0.70, 0.50),
    "volume_high": (1.50, 2.00),
    # drop of the share at or above the 97% line, and of the mean confidence
    "above_threshold_drop": (0.05, 0.10),
    "confidence_drop": (0.03, 0.05),
    # rise of the share sent to the agent and of the share other or unseen
    "sent_to_agent_rise": (0.05, 0.10),
    "other_unseen_rise": (0.05, 0.08),
}

MODEL_OWNER = "Model owner (CEVA Data & Analytics)"
TEAM_LEAD = "Account Support team lead"
# signal family -> (who acts, what they do: check, relabel, retrain)
ACTIONS = {
    "volume": (
        TEAM_LEAD,
        "Check whether it is expected (bol peak or sale, a new stream, a TOPdesk or mail outage). "
        "If not, tell the model owner. Volume alone is no reason to retrain.",
    ),
    "mix": (
        MODEL_OWNER,
        "Check the recall of this Category in the last evaluation run and read 20 tickets of the week "
        "with the team lead. Relabel if the labels or the bol template changed. Retrain (ceva-build, "
        "ceva-train) once 4 weeks of the new mix exist, then record an evaluation run.",
    ),
    "confidence": (
        MODEL_OWNER,
        "Check the F1 trend and read 20 tickets the helper left to the agent this week. If they are a "
        "new kind of request: label at least 50 with the team lead, retrain (ceva-train), record an "
        "evaluation run and move the reference period to the new test period.",
    ),
    "unseen": (
        TEAM_LEAD,
        "Check which Type lines or Categories are new. If bol or CEVA introduced them: add them to the "
        "guideline (registry.yaml) and the label list, and ask the model owner to relabel and retrain.",
    ),
    "few": (
        MODEL_OWNER,
        "Not checked: too few tickets for the limits. Check that the export holds the whole week.",
    ),
    "threshold": (
        MODEL_OWNER,
        "Expected after a retrain: the share above the line can jump. Record an evaluation run and "
        "move the reference period to the new model's test period.",
    ),
}


class MonitorError(ValueError):
    """Input the monitor cannot use (no tickets in the reference, a changed history file)."""


# ---------------------------------------------------------------- the tickets and what the helper does with them
def read_only(path):
    """Open a SQLite file read-only: the monitor never changes the simulated TOPdesk."""
    if not Path(path).exists():
        raise MonitorError(f"{path} not found: run ceva-build first (check CEVA_DATA_DIR)")
    return sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)


def read_tickets(sim_dir):
    """The tickets of the simulated TOPdesk (creation time, saved Category, first email) and the rules."""
    with read_only(Path(sim_dir) / "simulated_topdesk.sqlite") as db:
        tickets = pd.read_sql(
            'SELECT "Call Number", "Date/time of creation" AS created, "Category", request '
            "FROM incidents",
            db,
        )
    with read_only(Path(sim_dir) / "helper_store.sqlite") as db:
        # S608: the table names come from the fixed list, never from input.
        lk = {
            name: pd.read_sql(f"SELECT * FROM lookup_{name}", db)  # noqa: S608
            for name in ["category", "subcategory", "site"]
        }
        settings = pd.read_sql("SELECT * FROM settings", db).iloc[0]
    tickets["created"] = pd.to_datetime(tickets["created"])
    lookups = {k: dict(zip(v.iloc[:, 0], v["value"], strict=False)) for k, v in lk.items()}
    return tickets, lookups, settings


def helper_view(tickets, lookups, field_model=None):
    """Per ticket, what the monitor needs from the helper. Nothing of it is saved.

    Returns a frame with created, category, unknown_type (Type line not in the guideline), and with
    a model also confidence, above (confidence at or above the 97% line) and sent_to_agent; and the
    97% line in use (None without a model).
    """
    parts = [clean_email(r or "") for r in tickets["request"]]
    forms = [read_form(p["body"]) for p in parts]
    kinds = [classify(p, f) for p, f in zip(parts, forms, strict=True)]
    view = pd.DataFrame(
        {
            "created": tickets["created"].to_numpy(),
            "category": tickets["Category"].to_numpy(),
            "unknown_type": [bool(k.get("unknown_type")) for k in kinds],
        }
    )
    if field_model is None:
        return view, None
    from ceva_helper.fields.field_model import check_each_other

    guess = field_model.guess_many(parts, forms)
    meaning = field_model.has_meaning and not field_model.note  # the ensemble really answered
    line = field_model.b["embed"]["t_cat"] if meaning else field_model.b["t_cat"]
    sent = []
    for form, kind, (_, g) in zip(forms, kinds, guess.iterrows(), strict=True):
        props, _choices = check_each_other(propose_fields(form, kind, lookups), g.to_dict())
        sent.append("Category" not in props)
    view["confidence"] = guess["conf_cat"].to_numpy(dtype=float)
    view["above"] = view["confidence"] >= (line if line is not None else 2.0)
    view["sent_to_agent"] = sent
    return view, line


# ---------------------------------------------------------------- the signals
def period_start(created, period="week"):
    """First day of the week (Monday) or month of each creation time."""
    days = pd.to_datetime(created).dt.normalize()
    if period == "week":
        return days - pd.to_timedelta(days.dt.weekday, unit="D")
    if period == "month":
        return days - pd.to_timedelta(days.dt.day - 1, unit="D")
    raise MonitorError(f"unknown period {period!r}; choose week or month")


def period_end(start, period="week"):
    """The day after the last day of the period that starts on start."""
    return start + (pd.Timedelta(days=7) if period == "week" else pd.offsets.MonthBegin(1))


def psi(reference_share, current_share):
    """Population stability index: sum of (cur - ref) * ln(cur / ref) over the classes of both.

    Shares are smoothed with EPS, so a class that one side lacks gives a large finite value.
    """
    classes = sorted(set(reference_share) | set(current_share))
    ref = np.array([reference_share.get(c, 0.0) for c in classes]) + EPS
    cur = np.array([current_share.get(c, 0.0) for c in classes]) + EPS
    ref, cur = ref / ref.sum(), cur / cur.sum()
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def summarise(view, known_categories):
    """The signals of one group of tickets (one week, or the whole reference)."""
    cats = view["category"].fillna(NO_CATEGORY).replace("", NO_CATEGORY)
    counts = cats.value_counts()
    other = cats.str.casefold().isin(OTHER_CATEGORIES)
    unseen = ~cats.isin(known_categories) | view["unknown_type"].astype(bool)
    out = {
        "tickets": len(view),
        "counts": counts.to_dict(),
        "shares": (counts / len(view)).to_dict(),
        "share_other_or_unseen": float((other | unseen).mean()),
    }
    if "confidence" in view:
        out["share_above_threshold"] = float(view["above"].mean())
        out["mean_confidence"] = float(view["confidence"].mean())
        out["share_sent_to_agent"] = float(view["sent_to_agent"].mean())
    return out


def _level(size, limits):
    """'alert', 'warn' or None for a change of this size against (warn, alert)."""
    warn, alert = limits
    return "alert" if size >= alert else "warn" if size >= warn else None


def check(week, ref):
    """Compare one week's signals with the reference. Returns (signal, value, reference, level, family)."""
    found = []
    if week["tickets"] < LIMITS["min_tickets"]:
        return [("tickets", week["tickets"], LIMITS["min_tickets"], "info", "few")]

    ratio = week["tickets"] / ref["tickets_per_period"]
    low, high = LIMITS["volume_low"], LIMITS["volume_high"]
    level = "alert" if ratio <= low[1] or ratio >= high[1] else None
    level = level or ("warn" if ratio <= low[0] or ratio >= high[0] else None)
    if level:
        found.append(
            ("tickets", week["tickets"], round(ref["tickets_per_period"], 1), level, "volume")
        )

    value = psi(ref["shares"], week["shares"])
    if level := _level(value, LIMITS["psi"]):
        found.append(("psi_category", value, 0.0, level, "mix"))
    for cat in sorted(set(ref["shares"]) | set(week["shares"])):
        now, before = week["shares"].get(cat, 0.0), ref["shares"].get(cat, 0.0)
        if level := _level(abs(now - before), LIMITS["share_change"]):
            found.append((f"share: {cat}", now, before, level, "mix"))

    for signal, limit, sign, family in [
        ("share_above_threshold", "above_threshold_drop", -1, "confidence"),
        ("mean_confidence", "confidence_drop", -1, "confidence"),
        ("share_sent_to_agent", "sent_to_agent_rise", +1, "confidence"),
        ("share_other_or_unseen", "other_unseen_rise", +1, "unseen"),
    ]:
        if signal in week and signal in ref:
            change = sign * (week[signal] - ref[signal])
            if level := _level(change, LIMITS[limit]):
                found.append((signal, week[signal], ref[signal], level, family))
    return found


def full_periods(created, reference, period="week"):
    """The full periods in the data, and those of them that lie inside the reference.

    A period is full when the data covers all its days, so a half week at either end of an export
    is never compared.

    Raises:
        MonitorError: no full period in the reference.
    """
    created = pd.to_datetime(pd.Series(created))
    starts = period_start(created, period)
    first_day = created.min().normalize()
    last_day = created.max().normalize() + pd.Timedelta(days=1)
    full = [
        p for p in sorted(starts.unique()) if p >= first_day and period_end(p, period) <= last_day
    ]
    ref_from, ref_to = (pd.Timestamp(d) for d in reference)
    ref_periods = [p for p in full if p >= ref_from and period_end(p, period) <= ref_to]
    if not ref_periods:
        raise MonitorError(
            f"no full {period} between {ref_from.date()} and {ref_to.date()} to use as the reference"
        )
    return full, ref_periods


def monitor(view, *, reference, line=None, period="week", start=None, last_line=None, ran_on=None):
    """All signals and alerts per full period, compared with the reference.

    Args:
        view: per-ticket frame of helper_view.
        reference: (first day, day after the last day) of the reference period.
        line: the 97% line the model used (None without a model).
        period: "week" or "month".
        start: first period to report (default: the start of the reference).
        last_line: the 97% line of the last recorded period, to flag a change of model.
        ran_on: date of this run (for the run_id), default today.

    Returns:
        (signal rows, alert rows) in the columns of MONITORING_COLUMNS and ALERT_COLUMNS.

    Raises:
        MonitorError: no full period in the reference.
    """
    ran_on = ran_on or date.today().isoformat()
    view = view.assign(period=period_start(view["created"], period))
    full, ref_periods = full_periods(view["created"], reference, period)
    in_ref = view["period"].isin(ref_periods)
    ref_view = view[in_ref]
    known = set(ref_view["category"].fillna(NO_CATEGORY).replace("", NO_CATEGORY))
    ref = summarise(ref_view, known)
    ref["tickets_per_period"] = len(ref_view) / len(ref_periods)

    start = pd.Timestamp(start) if start is not None else ref_periods[0]
    signals, alerts = [], []
    for p in (p for p in full if p >= start):
        day = str(pd.Timestamp(p).date())
        run_id = f"monitor_{day}_ran_{ran_on}"
        week = summarise(view[view["period"] == p], known)
        values = {"tickets": week["tickets"]}
        values |= {f"tickets: {c}": n for c, n in sorted(week["counts"].items())}
        values |= {f"share: {c}": s for c, s in sorted(week["shares"].items())}
        values["psi_category"] = psi(ref["shares"], week["shares"])
        for k in ("share_above_threshold", "mean_confidence", "share_sent_to_agent"):
            if k in week:
                values[k] = week[k]
        values["share_other_or_unseen"] = week["share_other_or_unseen"]
        if line is not None:
            values["threshold_category"] = line
        signals += [
            {"run_id": run_id, "run_date": day, "signal_name": k, "value": _fmt(v)}
            for k, v in values.items()
        ]
        found = check(week, ref)
        if line is not None and last_line is not None and abs(line - last_line) > 1e-9:
            found.append(("threshold_category", line, last_line, "info", "threshold"))
            last_line = line  # flag the change once, on the first new period
        for signal, value, before, level, family in found:
            owner, action = ACTIONS[family]
            alerts.append(
                {
                    "run_id": run_id,
                    "run_date": day,
                    "signal_name": signal,
                    "value": _fmt(value),
                    "reference": _fmt(before),
                    "change": _fmt(value - before),
                    "level": level,
                    "owner": owner,
                    "action": action,
                }
            )
    return signals, alerts


def _fmt(value):
    """Numbers with 4 decimals (whole numbers as they are), the rest as text."""
    if isinstance(value, bool | np.bool_):
        return str(int(value))
    if isinstance(value, int | np.integer):
        return str(int(value))
    if isinstance(value, float | np.floating):
        return f"{float(value):.4f}"
    return str(value)


# ---------------------------------------------------------------- the history files
def _read(path, columns):
    """Rows of one history file; refuses a file whose header is not the documented one."""
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != columns:
            raise MonitorError(f"{path.name} does not have the documented columns {columns}")
        return list(reader)


def _append(path, columns, rows):
    """Append rows (header first for a new file). Never rewrites a row."""
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="raise")
        if new:
            writer.writeheader()
        writer.writerows(rows)


def recorded(out_dir):
    """The periods the monitor already recorded, and the 97% line of the last one (or None)."""
    rows = [
        r
        for r in _read(Path(out_dir) / "monitoring.csv", MONITORING_COLUMNS)
        if r["run_id"].startswith("monitor_")
    ]
    lines = sorted(
        (r["run_date"], r["value"]) for r in rows if r["signal_name"] == "threshold_category"
    )
    return {r["run_date"] for r in rows}, (float(lines[-1][1]) if lines else None)


def record(out_dir, signals, alerts):
    """Append the periods that are not recorded yet. Returns (new signal rows, new alert rows)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    done, _ = recorded(out_dir)
    _read(out_dir / "monitoring_alerts.csv", ALERT_COLUMNS)  # header check before writing
    signals = [r for r in signals if r["run_date"] not in done]
    alerts = [r for r in alerts if r["run_date"] not in done]
    if signals:
        _append(out_dir / "monitoring.csv", MONITORING_COLUMNS, signals)
    if alerts or not (out_dir / "monitoring_alerts.csv").exists():
        _append(out_dir / "monitoring_alerts.csv", ALERT_COLUMNS, alerts)
    return signals, alerts


def is_made_up(sim_dir, tickets):
    """True for the made-up data of ceva-made-up-data: in made_up_data, or Call Numbers M0000 ...."""
    try:
        inside = Path(sim_dir).resolve().is_relative_to(MADE_UP_DIR.resolve())
    except OSError:
        inside = False
    numbers = tickets["Call Number"].astype(str)
    return inside or (len(numbers) > 0 and bool(numbers.str.startswith("M0000 ").all()))


def default_out_dir():
    """research/evaluation in the repository (the dashboard's history), else <data>/14 Monitoring."""
    repo = PROJECT_DIR / "research" / "evaluation"
    return repo if repo.is_dir() else DATA_DIR / "14 Monitoring"


def load_model(sim_dir, test_start, mode):
    """The trained field model for the confidence signals, or (None, reason)."""
    if mode == "rules":
        return None, "--rules-only: no confidence signals"
    from ceva_helper.core.settings import local_ollama_only
    from ceva_helper.fields.field_model import FieldModel

    model, note = FieldModel.load(Path(sim_dir) / "field_model.joblib", test_start)
    if model is None:
        return None, note
    if mode == "words" and model.has_meaning:
        model = FieldModel({k: v for k, v in model.b.items() if k != "embed"})
    if model.has_meaning:
        local_ollama_only()  # the email text goes to Ollama: only on this laptop
    return model, ""


def main(argv=None):
    """Measure the ticket stream per period, record it and flag crossed limits (ceva-monitor)."""
    ap = argparse.ArgumentParser(
        prog="ceva-monitor",
        description=(
            "Watch the ticket stream for changes in categories, volumes and the helper's confidence. "
            "Reads the simulated TOPdesk of ceva-build (read-only), appends one row per signal and "
            "week to monitoring.csv and every crossed limit to monitoring_alerts.csv. Exit code 2 "
            "when a limit is crossed at alert level."
        ),
    )
    ap.add_argument(
        "--sim", default=None, help="folder 10 of the data folder (default: CEVA_DATA_DIR)"
    )
    ap.add_argument(
        "--out-dir", default=None, help="folder of the run history (default: research/evaluation)"
    )
    ap.add_argument("--period", choices=["week", "month"], default="week")
    ap.add_argument(
        "--reference-from",
        default=None,
        help="first day of the reference period (default: CEVA_TEST_START, the model's test period)",
    )
    ap.add_argument(
        "--reference-weeks", type=int, default=8, help="length of the reference period (8 weeks)"
    )
    ap.add_argument("--from", dest="start", default=None, help="first period to record")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--words-only", action="store_true", help="the words model, without Ollama")
    group.add_argument("--rules-only", action="store_true", help="no model: no confidence signals")
    ap.add_argument(
        "--dry-run", action="store_true", help="print the alerts, write nothing to the history"
    )
    a = ap.parse_args(argv)

    sim = Path(a.sim) if a.sim else SIM_DIR
    out_dir = Path(a.out_dir) if a.out_dir else default_out_dir()
    try:
        print(f"Reading the simulated TOPdesk in {sim} (read-only) ...")
        tickets, lookups, settings = read_tickets(sim)
        if a.out_dir is None and is_made_up(sim, tickets):
            raise MonitorError(
                "this is made-up data: give --out-dir <a scratch folder>, so made-up weeks never "
                "enter the real run history"
            )
        ref_from = pd.Timestamp(a.reference_from or settings["test_start"] or TEST_START)
        reference = (ref_from, ref_from + pd.Timedelta(weeks=a.reference_weeks))
        _, ref_periods = full_periods(tickets["created"], reference, a.period)
        done, last_line = recorded(out_dir)
        # only the reference and the periods not recorded yet go through the helper
        keep = (tickets["created"] >= ref_periods[0]) & (
            tickets["created"] < period_end(ref_periods[-1], a.period)
        )
        if a.start:
            keep |= tickets["created"] >= pd.Timestamp(a.start)
        elif done and not a.dry_run:
            keep |= tickets["created"] >= period_end(pd.Timestamp(max(done)), a.period)
        else:
            keep |= tickets["created"] >= ref_periods[0]
        tickets = tickets[keep].reset_index(drop=True)
        mode = "rules" if a.rules_only else "words" if a.words_only else "all"
        model, note = load_model(sim, settings["test_start"], mode)
        if note:
            print(f"No confidence signals: {note}")
        view, line = helper_view(tickets, lookups, model)
        if model is not None and model.note:
            print(model.note)
        signals, alerts = monitor(
            view,
            reference=reference,
            line=line,
            period=a.period,
            start=a.start,
            last_line=last_line,
        )
        if not a.dry_run:
            signals, alerts = record(out_dir, signals, alerts)
    except MonitorError as e:
        print(f"Not recorded: {e}", file=sys.stderr)
        return 1

    periods = sorted({r["run_date"] for r in signals})
    where = "(dry run, nothing written)" if a.dry_run else f"to {out_dir}"
    print(
        f"Reference: {len(ref_periods)} full {a.period}(s), {ref_periods[0].date()} to "
        f"{(period_end(ref_periods[-1], a.period) - pd.Timedelta(days=1)).date()}. "
        f"{len(periods)} new {a.period}(s) recorded {where}"
        + (f": {periods[0]} to {periods[-1]}" if periods else " (all were recorded before)")
    )
    for r in alerts:
        print(
            f"  {r['level'].upper():5s} {r['run_date']}  {r['signal_name']}: {r['value']} "
            f"(reference {r['reference']})  -> {r['owner']}"
        )
    if not alerts:
        print("  No limit crossed.")
    return 2 if any(r["level"] == "alert" for r in alerts) else 0


if __name__ == "__main__":
    sys.exit(main())
