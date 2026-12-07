"""The F1 dashboard of ceva-app ("Results on unseen tickets").

Micro F1, coverage, method comparison and per-class precision/recall/F1 for the scores in `res`
(see sim_live.py).
"""

import altair as alt
import pandas as pd
import streamlit as st

from ceva_helper.apps.sim_scores import LEVELS

F1_HELP = (
    "Filled tickets: the headline, F1 where the helper filled the field. "
    "All tickets: an empty field counts as a miss (lower recall), never as a wrong answer."
)


def _pct(value) -> str:
    """Format a share as a percentage, or a dash when missing."""
    return "-" if value is None or pd.isna(value) else f"{value:.1%}"


def _method_comparison_frame(methods: dict[str, dict], use_all_tickets: bool) -> pd.DataFrame:
    """Build a summary table of micro F1 and coverage across all evaluated methods."""
    f1_key = "micro_f1_incl_abstain" if use_all_tickets else "micro_f1"
    rows = []
    for method_name, data in methods.items():
        for level, label in LEVELS.items():
            lvl = data["levels"][level]
            nums = lvl["numbers"]
            rows.append(
                {
                    "Method": method_name,
                    "Field": label,
                    "Micro F1 (filled)": nums["micro_f1"] if nums else float("nan"),
                    "Micro F1 (all tickets)": (
                        nums["micro_f1_incl_abstain"] if nums else float("nan")
                    ),
                    "Coverage": lvl["coverage"],
                    "Active F1": nums[f1_key] if nums else float("nan"),
                    "Covered": nums["n_covered"] if nums else 0,
                }
            )
    return pd.DataFrame(rows)


def _render_overview_tab(res: dict, method_name: str, use_all_tickets: bool) -> None:
    """Render method comparison charts, table, and disagreement summary."""
    comp = _method_comparison_frame(res["methods"], use_all_tickets)
    f1_label = "Micro F1 (all tickets)" if use_all_tickets else "Micro F1 (filled)"

    if not comp.empty:
        left, right = st.columns(2)
        with left, st.container(border=True):
            st.subheader(f"{f1_label} by method")
            f1_chart = (
                alt.Chart(comp)
                .mark_bar()
                .encode(
                    x=alt.X("Method:N", sort=list(res["methods"]), title=None),
                    y=alt.Y(
                        "Active F1:Q",
                        title=f1_label,
                        scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(format="%"),
                    ),
                    xOffset="Field:N",
                    color=alt.Color("Field:N", title=None, legend=alt.Legend(orient="bottom")),
                    tooltip=[
                        "Method",
                        "Field",
                        alt.Tooltip("Active F1:Q", title=f1_label, format=".1%"),
                        alt.Tooltip("Coverage:Q", format=".1%"),
                    ],
                )
            )
            st.altair_chart(f1_chart, alt=f"{f1_label} across methods")
        with right, st.container(border=True):
            st.subheader("Coverage by method")
            cov_chart = (
                alt.Chart(comp)
                .mark_bar()
                .encode(
                    x=alt.X("Method:N", sort=list(res["methods"]), title=None),
                    y=alt.Y(
                        "Coverage:Q",
                        title="Share filled by helper",
                        scale=alt.Scale(domain=[0, 1]),
                        axis=alt.Axis(format="%"),
                    ),
                    xOffset="Field:N",
                    color=alt.Color("Field:N", title=None, legend=alt.Legend(orient="bottom")),
                    tooltip=[
                        "Method",
                        "Field",
                        alt.Tooltip("Coverage:Q", format=".1%"),
                        "Covered",
                    ],
                )
            )
            st.altair_chart(cov_chart, alt="Coverage across methods")

    with st.container(border=True):
        st.subheader("Method comparison")
        st.dataframe(
            comp.drop(columns=["Active F1"]),
            hide_index=True,
            width="stretch",
            column_config={
                "Micro F1 (filled)": st.column_config.NumberColumn(
                    "Micro F1 (filled)", format="percent"
                ),
                "Micro F1 (all tickets)": st.column_config.NumberColumn(
                    "Micro F1 (all tickets)", format="percent"
                ),
                "Coverage": st.column_config.NumberColumn("Coverage", format="percent"),
                "Covered": st.column_config.NumberColumn("Filled tickets"),
            },
        )
        dis = res["methods"][method_name]["disagreements"]
        if dis is not None:
            st.caption(
                f"{method_name}: on {dis['two_choices']} tickets our rule and the model disagree "
                f"on the Category, so the agent gets two choices; the right answer is one of the "
                f"two on {dis['right_answer_in_two_choices']} of them. On "
                f"{dis['subcategory_choice_only']} more tickets only the Subcategory is left to choose."
            )


def _render_per_class_tab(method_data: dict, method_name: str) -> None:
    """Render per-class precision, recall, F1, and support chart and table."""
    with st.container(border=True):
        level = st.segmented_control(
            "Level",
            list(LEVELS),
            default="subcategory",
            required=True,
            format_func=LEVELS.get,
            key="sim_dash_level",
        )
        rows = pd.DataFrame(method_data["levels"][level]["classes"])
        if rows.empty:
            proposed = pd.DataFrame(method_data["levels"][level]["proposed"])
            st.info(
                f"No ticket has a saved {LEVELS[level]} in TOPdesk, so precision, recall and F1 "
                "cannot be computed yet. This is what the helper proposed instead.",
                icon=":material/info:",
            )
            if not proposed.empty:
                st.dataframe(
                    proposed,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "class_name": "Class",
                        "proposed": st.column_config.NumberColumn("Proposed for (tickets)"),
                    },
                )
            return

        max_support = int(rows["support"].max())
        default_support = 20 if max_support >= 20 else 0
        min_support = st.number_input(
            "Minimum support",
            min_value=0,
            value=default_support,
            step=10,
            key=f"sim_min_support_{level}_{max_support >= 20}",
        )
        table = rows.loc[rows["support"] >= min_support].sort_values("support", ascending=False)
        st.subheader(f"{LEVELS[level]} classes ({method_name})")
        if table.empty:
            st.info("No class has this much support. Lower the minimum support.")
            return

        bars = table.melt(id_vars=["class_name", "support"], value_vars=["precision", "recall"])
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
                color=alt.Color("variable:N", title=None, legend=alt.Legend(orient="bottom")),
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
            width="stretch",
            column_config={
                "class_name": "Class",
                "precision": st.column_config.NumberColumn("Precision", format="percent"),
                "recall": st.column_config.NumberColumn("Recall", format="percent"),
                "f1": st.column_config.NumberColumn("F1", format="percent"),
                "support": st.column_config.NumberColumn("Support (true tickets)"),
            },
        )


def render_dashboard(res: dict, fields_tab, unseen_label: str = "Unseen tickets") -> None:
    """Draw the method choice, the headline numbers and the tabs for the scores in `res`.

    Args:
        res: n_unseen, n_scored, active_method, methods and note, as sim_live.read() builds them.
        fields_tab: called inside the third tab to draw the per-field counts.
        unseen_label: the name of the first headline number.
    """
    if res["note"]:
        st.info(res["note"], icon=":material/info:")

    method_names = list(res["methods"])
    with st.container(horizontal=True):
        default_idx = (
            method_names.index(res["active_method"])
            if res["active_method"] in method_names
            else len(method_names) - 1
        )
        method_name = st.selectbox("Method", method_names, index=default_idx, key="sim_method")
        f1_variant = st.segmented_control(
            "F1 counted on",
            ["Filled tickets", "All tickets"],
            default="Filled tickets",
            required=True,
            key="sim_f1_variant",
            help=F1_HELP,
        )

    use_all_tickets = f1_variant == "All tickets"
    f1_key = "micro_f1_incl_abstain" if use_all_tickets else "micro_f1"
    method_data = res["methods"][method_name]
    levels = method_data["levels"]

    with st.container(horizontal=True):
        st.metric(unseen_label, res["n_unseen"], border=True)
        for level, label in LEVELS.items():
            st.metric(f"With saved {label}", levels[level]["n_saved"], border=True)
        for level, label in LEVELS.items():
            nums = levels[level]["numbers"]
            st.metric(
                f"{label} micro F1",
                _pct(nums[f1_key] if nums else None),
                border=True,
                help=F1_HELP,
            )
        for level, label in LEVELS.items():
            st.metric(f"{label} coverage", _pct(levels[level]["coverage"]), border=True)

    if all(levels[level]["n_saved"] == 0 for level in LEVELS):
        st.info(
            "No ticket has a saved Category or Subcategory in TOPdesk, so F1 cannot be computed: "
            "it compares the helper with the value the agent saved. Coverage is shown. Try an "
            "earlier 'Created from' date, where agents have already categorised the tickets.",
            icon=":material/info:",
        )

    overview_tab, class_tab, fields_tab_ = st.tabs(
        [
            ":material/show_chart: F1 & method comparison",
            ":material/category: Per class",
            ":material/table_rows: All five fields",
        ]
    )
    with overview_tab:
        _render_overview_tab(res, method_name, use_all_tickets)
    with class_tab:
        _render_per_class_tab(method_data, method_name)
    with fields_tab_:
        fields_tab()
