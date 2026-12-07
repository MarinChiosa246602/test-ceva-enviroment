"""The Monitoring tab of the evaluation dashboard: the signals and flags that ceva-monitor records.

Reads two of the history files: monitoring.csv (run_id, run_date, signal_name, value; run_date is
the first day of the week) and monitoring_alerts.csv (every crossed limit with its owner and
action). It shows a flag banner for the latest week, then grouped charts so the many per-Category
signals do not each get their own chart.
"""

import altair as alt
import pandas as pd
import streamlit as st

MODEL_SIGNALS = {
    "share_above_threshold": "At or above the 97% line",
    "mean_confidence": "Mean confidence",
    "share_sent_to_agent": "Sent to the agent",
    "share_other_or_unseen": "Other or unseen",
}
LEVEL_ICON = {"alert": ":red[**ALERT**]", "warn": ":orange[**WARN**]", "info": ":gray[**INFO**]"}


def latest_flags(alerts: pd.DataFrame, monitoring: pd.DataFrame) -> tuple[str | None, pd.DataFrame]:
    """The latest monitored week and its flags (empty when no limit was crossed)."""
    if monitoring.empty:
        return None, pd.DataFrame()
    week = str(monitoring["run_date"].max())
    if alerts.empty:
        return week, pd.DataFrame()
    return week, alerts.loc[alerts["run_date"] == week]


def banner(monitoring: pd.DataFrame, alerts: pd.DataFrame) -> None:
    """One line at the top of the page: the latest week's monitoring flag, if any."""
    week, flags = latest_flags(alerts, monitoring)
    if week is None or flags.empty:
        return
    n_alert = int((flags["level"] == "alert").sum())
    n_warn = int((flags["level"] == "warn").sum())
    text = f"Monitoring, week of {week}: {n_alert} alert(s), {n_warn} warning(s). See *Monitoring*."
    if n_alert:
        st.error(text, icon=":material/notification_important:")
    elif n_warn:
        st.warning(text, icon=":material/warning:")


def _line(rows: pd.DataFrame, title: str, alt_text: str, *, percent=True, rules=()) -> None:
    """A line per series over the weeks, with optional horizontal limit lines."""
    y = alt.Y(
        "value:Q",
        title=title,
        axis=alt.Axis(format="%") if percent else alt.Axis(),
        scale=alt.Scale(zero=True),
    )
    chart = (
        alt.Chart(rows)
        .mark_line(point=True)
        .encode(
            x=alt.X("run_date:N", title="Week (Monday)", axis=alt.Axis(labelAngle=-30)),
            y=y,
            color=alt.Color("series:N", title=None, legend=alt.Legend(orient="bottom", columns=3)),
            tooltip=[
                alt.Tooltip("run_date:N", title="Week"),
                alt.Tooltip("series:N", title="Signal"),
                alt.Tooltip("value:Q", title=title, format=".1%" if percent else ".3f"),
            ],
        )
    )
    for value, label in rules:
        chart += (
            alt.Chart(pd.DataFrame({"value": [value], "label": [label]}))
            .mark_rule(strokeDash=[4, 4], color="gray")
            .encode(y="value:Q", tooltip=["label"])
        )
    st.altair_chart(chart, alt=alt_text)


def show(monitoring: pd.DataFrame, alerts: pd.DataFrame, note) -> None:
    """The whole Monitoring tab."""
    if monitoring.empty:
        with st.container(border=True):
            st.info(
                "No monitoring signals recorded yet. Run `uv run ceva-monitor` after `ceva-build` "
                "on the newest export; it adds one row per signal and week to `monitoring.csv`.",
                icon=":material/info:",
            )
            note("monitoring")
        return

    mon = monitoring.copy()
    mon["value"] = pd.to_numeric(mon["value"], errors="coerce")
    weeks = sorted(mon["run_date"].unique(), reverse=True)

    with st.container(border=True):
        st.subheader("Flags")
        week = st.selectbox("Week", weeks, help="Latest first. A week is dated on its Monday.")
        flags = alerts.loc[alerts["run_date"] == week] if not alerts.empty else pd.DataFrame()
        if flags.empty:
            st.success(f"Week of {week}: no limit crossed.", icon=":material/check_circle:")
        else:
            order = {"alert": 0, "warn": 1, "info": 2}
            for _, f in flags.sort_values("level", key=lambda s: s.map(order.get)).iterrows():
                level = str(f["level"])
                st.markdown(
                    f"{LEVEL_ICON.get(level, level)} **{f['signal_name']}**: "
                    f"{f['value']} (reference {f['reference']})  \n"
                    f"**Who:** {f['owner']}. **What:** {f['action']}"
                )
        note("monitoring_flags")

    left, right = st.columns(2)
    with left, st.container(border=True):
        st.subheader("Tickets per week")
        rows = mon.loc[mon["signal_name"] == "tickets"].assign(series="All tickets")
        _line(rows, "Tickets", "Ticket volume per week", percent=False)
        note("monitoring_volume")
    with right, st.container(border=True):
        st.subheader("Category mix (PSI)")
        rows = mon.loc[mon["signal_name"] == "psi_category"].assign(series="PSI vs reference")
        _line(
            rows,
            "PSI",
            "Population stability index of the Category mix per week",
            percent=False,
            rules=[(0.10, "warn at 0.10"), (0.25, "alert at 0.25")],
        )
        note("monitoring_psi")

    left, right = st.columns(2)
    with left, st.container(border=True):
        st.subheader("Share of each Category")
        rows = mon.loc[mon["signal_name"].str.startswith("share: ")]
        rows = rows.assign(series=rows["signal_name"].str.removeprefix("share: "))
        _line(rows, "Share of the week's tickets", "Share of each Category per week")
        note("monitoring_mix")
    with right, st.container(border=True):
        st.subheader("Helper confidence")
        rows = mon.loc[mon["signal_name"].isin(list(MODEL_SIGNALS))]
        if rows.empty:
            st.info("No confidence signals: the monitor ran without a trained model (ceva-train).")
        else:
            rows = rows.assign(series=rows["signal_name"].map(MODEL_SIGNALS.get))
            _line(rows, "Share or confidence", "The helper's confidence signals per week")
        note("monitoring_confidence")

    known = ["tickets", "psi_category", "threshold_category", *MODEL_SIGNALS]
    other = mon.loc[~mon["signal_name"].isin(known) & ~mon["signal_name"].str.contains(": ")]
    for key, rows in other.groupby("signal_name"):  # signals of another source, one chart each
        name = str(key)
        with st.container(border=True):
            st.markdown(f"**{name}**")
            _line(rows.assign(series=name), name, f"{name} per run", percent=False)

    if not alerts.empty:
        with st.expander(f"Every flag so far ({len(alerts)})", icon=":material/history:"):
            st.dataframe(
                alerts.sort_values("run_date", ascending=False),
                hide_index=True,
                alt="Every crossed monitoring limit with its week, value, reference, owner and action",
            )
