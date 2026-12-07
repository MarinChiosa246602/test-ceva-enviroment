"""Model-evaluation dashboard: Category and Subcategory micro F1 over the recorded runs.

Reads the run history (runs.csv, class_metrics.csv, monitoring.csv) that run_evaluation.py writes,
so it shows a new run as soon as it is recorded: refresh the page. Chart notes come from
docs/dashboard/chart-notes.md (the same text as the Tableau build).

A third source, "Live from TOPdesk", reads tickets through the TOPdesk API instead, scores them
in memory and saves nothing (live_view.py). It only runs when the page answers on this laptop only.

RUN (from the top folder of the repository)
  uv run streamlit run research/evaluation/eval_dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
"""

import re
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import monitoring_view

HERE = Path(__file__).resolve().parent
NOTES_FILE = HERE.parents[1] / "docs" / "dashboard" / "chart-notes.md"
SOURCES = {"Real runs": HERE, "Demo (made up)": HERE / "demo"}
LIVE = "Live from TOPdesk"
VERSION_TOOLTIP = [
    alt.Tooltip("run_id:N", title="Run"),
    alt.Tooltip("run_date:N", title="Date"),
    alt.Tooltip("method:N", title="Method"),
    alt.Tooltip("model_version:N", title="Model"),
    alt.Tooltip("prompt_version:N", title="Rules (prompt)"),
    alt.Tooltip("test_set_version:N", title="Test set"),
]
LEVEL_NAMES = {"category": "Category", "subcategory": "Subcategory"}


@st.cache_data(max_entries=8)
def load(
    folder: str, stamp: tuple
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The four history files of a folder (empty frames where a file is missing).

    stamp (the files' change times) is only there so a newly recorded run shows on refresh.
    """
    frames = []
    for name in ("runs.csv", "class_metrics.csv", "monitoring.csv", "monitoring_alerts.csv"):
        path = Path(folder) / name
        ok = path.exists() and path.stat().st_size > 0
        frames.append(pd.read_csv(path, keep_default_na=False, na_values=[""]) if ok else None)
    runs, classes, monitoring, alerts = (f if f is not None else pd.DataFrame() for f in frames)
    return prepare_runs(runs), classes, monitoring, alerts


def prepare_runs(runs: pd.DataFrame) -> pd.DataFrame:
    """Order the runs (a file order breaks ties of one day) and add the short axis label."""
    if runs.empty:
        return runs
    runs = runs.copy()
    runs["order"] = range(len(runs))
    runs = runs.sort_values(["run_date", "order"])
    runs["run"] = runs["run_date"] + " · " + runs["method"]
    repeated = runs["run"].duplicated(keep=False)
    runs.loc[repeated, "run"] = runs["run_date"] + " · " + runs["run_id"]
    return runs


@st.cache_data(ttl="1m")
def chart_notes() -> dict[str, tuple[str, str]]:
    """Chart key -> (what it shows, if it drops), from docs/dashboard/chart-notes.md."""
    notes = {}
    for block in NOTES_FILE.read_text(encoding="utf-8").split("\n## ")[1:]:
        key = block.splitlines()[0].strip()
        shows = re.search(r"\*\*What it shows:\*\*\s*(.+)", block)
        drops = re.search(r"\*\*If it drops:\*\*\s*(.+)", block)
        notes[key] = (shows.group(1) if shows else "", drops.group(1) if drops else "")
    return notes


def note(key: str) -> None:
    """The two-line chart note under a chart."""
    shows, drops = chart_notes().get(key, ("", ""))
    st.caption(f"**What it shows:** {shows}  \n**If it drops:** {drops}")


def lines(runs: pd.DataFrame, columns: dict[str, str], title: str, alt_text: str) -> None:
    """A line per column over the runs, with the versions of each run in the tooltip."""
    long = runs.melt(
        id_vars=[
            "run",
            "run_id",
            "run_date",
            "method",
            "model_version",
            "prompt_version",
            "test_set_version",
        ],
        value_vars=list(columns),
        var_name="series",
        value_name="value",
    )
    long["series"] = long["series"].map(columns.get)
    chart = (
        alt.Chart(long)
        .mark_line(point=True)
        .encode(
            x=alt.X(
                "run:N",
                sort=list(runs["run"]),
                title=None,
                axis=alt.Axis(labelAngle=-30, labelLimit=240, labelOverlap=False),
            ),
            y=alt.Y(
                "value:Q", title=title, scale=alt.Scale(domain=[0, 1]), axis=alt.Axis(format="%")
            ),
            color=alt.Color("series:N", title=None, legend=alt.Legend(orient="bottom")),
            tooltip=[
                *VERSION_TOOLTIP,
                alt.Tooltip("series:N", title="Line"),
                alt.Tooltip("value:Q", title=title, format=".1%"),
            ],
        )
    )
    st.altair_chart(chart, alt=alt_text)


def main(
    *,
    page_config: bool = True,
    live: bool = True,
    default_source: str = "Real runs",
    source: str | None = None,
    frames: tuple | None = None,
) -> None:
    """Draw the dashboard. Another page (ceva-app) calls it with page_config=False and live=False.

    page_config: set the page title and layout (only once per page, so not inside another page).
    live: offer the "Live from TOPdesk" source (ceva-app has its own live page).
    default_source: the history shown first, a key of SOURCES.
    source: a key of SOURCES to show without the History control (the caller draws its own).
    frames: (runs, classes, monitoring, alerts) in the layout of the history files, to show those
        instead of a folder (ceva-app builds them from tickets read through the TOPdesk API).
    """
    if page_config:
        st.set_page_config(
            page_title="Model evaluation", page_icon=":material/monitoring:", layout="wide"
        )

    if frames is None:
        if source is None:
            with st.sidebar:
                source = st.segmented_control(
                    "History",
                    [*SOURCES, LIVE] if live else list(SOURCES),
                    default=default_source,
                    key="source",
                    required=True,
                )
        if source == LIVE:
            import live_view  # imported only here: it loads the TOPdesk tools

            live_view.show(note)
            st.stop()

        folder = SOURCES[source]
        stamp = tuple(f.stat().st_mtime if f.exists() else 0 for f in sorted(folder.glob("*.csv")))
        runs, classes, monitoring, alerts = load(str(folder), stamp)
    else:
        runs, classes, monitoring, alerts = frames
        runs = prepare_runs(runs)

    st.title("Model evaluation: Category and Subcategory")
    if frames is None and source != "Real runs":
        st.warning(
            "**DEMO DATA: made-up runs to show the layout. These are not real results.** "
            "Switch to *Real runs* in the sidebar for the recorded history.",
            icon=":material/science:",
        )
    monitoring_view.banner(monitoring, alerts)  # the latest week's monitoring flag, on every page

    if runs.empty:
        st.info(
            "No runs recorded yet. Record one per real change with "
            "`uv run python research/evaluation/run_evaluation.py --help`, then refresh this page. "
            "To see the layout first, run `uv run python research/evaluation/make_demo_history.py` and pick "
            "*Demo (made up)* in the sidebar.",
            icon=":material/info:",
        )
        if not monitoring.empty:  # the monitor can record weeks before any evaluation run exists
            monitoring_view.show(monitoring, alerts, note)
        st.stop()

    with st.sidebar:
        test_sets = list(dict.fromkeys(runs["test_set_version"][::-1]))  # latest first
        test_set = st.selectbox(
            "Test set",
            test_sets,
            help="Runs on different test sets are not comparable, so the charts show one at a time.",
        )
        f1_variant = st.segmented_control(
            "F1 counted on",
            ["Filled tickets", "All tickets"],
            default="Filled tickets",
            required=True,
            help="Filled tickets: the headline, F1 where the helper filled the field. All tickets: an "
            "empty field counts as a miss (lower recall), never as a wrong answer.",
        )

    runs = runs.loc[runs["test_set_version"] == test_set]
    suffix = "" if f1_variant == "Filled tickets" else "_incl_abstain"
    latest = runs.iloc[-1]
    previous = runs.iloc[-2] if len(runs) > 1 else None

    with st.container(horizontal=True):
        for label, col in [
            ("Category micro F1", f"micro_f1_category{suffix}"),
            ("Subcategory micro F1", f"micro_f1_subcategory{suffix}"),
            ("Category coverage", "coverage_category"),
            ("Subcategory coverage", "coverage_subcategory"),
        ]:
            value = latest[col]
            delta = None if previous is None or pd.isna(value) else f"{value - previous[col]:+.1%}"
            st.metric(
                label,
                "-" if pd.isna(value) else f"{value:.1%}",
                delta,
                delta_description="vs. previous run" if delta else None,
                border=True,
                chart_data=list(runs[col].fillna(0)),
                chart_type="line",
            )
    st.caption(
        f"Latest run **{latest['run_id']}** ({latest['run_date']}): method {latest['method']}, "
        f"model {latest['model_version']}, rules {latest['prompt_version']}, "
        f"{int(latest['n_tickets'])} test tickets."
    )

    trend_tab, class_tab, monitor_tab, history_tab = st.tabs(
        [
            ":material/show_chart: Trend and coverage",
            ":material/category: Per class",
            ":material/sensors: Monitoring",
            ":material/history: Run history",
        ]
    )

    with trend_tab:
        left, right = st.columns(2)
        with left, st.container(border=True):
            st.subheader("Micro F1 per run")
            lines(
                runs,
                {
                    f"micro_f1_category{suffix}": "Category",
                    f"micro_f1_subcategory{suffix}": "Subcategory",
                },
                "Micro F1",
                "Category and Subcategory micro F1 over the recorded runs",
            )
            note("trend")
        with right, st.container(border=True):
            st.subheader("Coverage per run")
            lines(
                runs,
                {"coverage_category": "Category", "coverage_subcategory": "Subcategory"},
                "Share filled by the helper",
                "Share of test tickets the helper filled, per run",
            )
            note("coverage")

    with class_tab:
        run_classes = classes.loc[classes["run_id"].isin(runs["run_id"])]
        with st.container(horizontal=True):
            run_pick = st.selectbox("Run", list(runs["run_id"][::-1]))
            level = st.segmented_control(
                "Level",
                list(LEVEL_NAMES),
                default="subcategory",
                required=True,
                format_func=lambda key: LEVEL_NAMES[key],
            )
            min_support = st.number_input("Minimum support", min_value=0, value=20, step=10)
        table = run_classes.loc[
            (run_classes["run_id"] == run_pick)
            & (run_classes["level"] == level)
            & (run_classes["support"] >= min_support)
        ].sort_values("support", ascending=False)

        with st.container(border=True):
            st.subheader(f"{LEVEL_NAMES[level]} classes in {run_pick}")
            if table.empty:
                st.info("No class has this much support in this run. Lower the minimum support.")
            else:
                bars = table.melt(
                    id_vars=["class_name", "support"], value_vars=["precision", "recall"]
                )
                st.altair_chart(
                    alt.Chart(bars)
                    .mark_bar()
                    .encode(
                        y=alt.Y("class_name:N", sort=list(table["class_name"]), title=None),
                        x=alt.X(
                            "value:Q",
                            title=None,
                            scale=alt.Scale(domain=[0, 1]),
                            axis=alt.Axis(format="%"),
                        ),
                        yOffset="variable:N",
                        color=alt.Color(
                            "variable:N", title=None, legend=alt.Legend(orient="bottom")
                        ),
                        tooltip=[
                            "class_name",
                            "variable",
                            alt.Tooltip("value:Q", format=".1%"),
                            "support",
                        ],
                    ),
                    alt=f"Precision and recall per {level} class, sorted by support",
                )
                st.dataframe(
                    table[["class_name", "precision", "recall", "f1", "support"]],
                    hide_index=True,
                    column_config={
                        "class_name": "Class",
                        "precision": st.column_config.NumberColumn("Precision", format="percent"),
                        "recall": st.column_config.NumberColumn("Recall", format="percent"),
                        "f1": st.column_config.NumberColumn("F1", format="percent"),
                        "support": st.column_config.NumberColumn("Support (true tickets)"),
                    },
                    alt=f"Precision, recall, F1 and support per {level} class",
                )
            note("per_class")

        with st.container(border=True):
            names = sorted(run_classes.loc[run_classes["level"] == level, "class_name"].unique())
            pick = st.selectbox("Class", names, key="class_trend")
            st.subheader(f"{pick} across runs")
            one = run_classes.loc[
                (run_classes["level"] == level) & (run_classes["class_name"] == pick)
            ]
            one = runs.merge(one, on="run_id", how="inner")
            if one.empty:
                st.info("This class has no scores on this test set.")
            else:
                lines(
                    one,
                    {"precision": "Precision", "recall": "Recall"},
                    "Score",
                    f"Precision and recall of {pick} over the runs",
                )
            note("class_trend")

    with monitor_tab:
        monitoring_view.show(monitoring, alerts, note)

    with history_tab, st.container(border=True):
        st.subheader(f"Runs on test set {test_set}")
        st.dataframe(
            runs.drop(columns=["order", "run"])[::-1],
            hide_index=True,
            column_config={
                c: st.column_config.NumberColumn(c, format="percent")
                for c in runs.columns
                if c.startswith(("micro_f1", "coverage"))
            },
            alt="Recorded evaluation runs with their versions and scores, newest first",
        )
        note("history")


if __name__ == "__main__":  # Streamlit runs the page file as __main__
    main()
