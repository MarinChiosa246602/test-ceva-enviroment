"""The "Live from TOPdesk" view of the evaluation dashboard: API data only, nothing saved.

The tickets are read through the TOPdesk API (GET requests only, the nine fields of --no-id),
the helper runs on them in memory with the rules from the rules file, and the page keeps only
the saved and proposed Category and Subcategory per ticket plus counts: no ticket number, no
text. No local data is used: no data folder, no field models, no supplier list, no draft. Nothing
is written to disk, and "Forget login and tickets" empties it all.

It only runs when the page answers on this laptop only:
  uv run streamlit run research/evaluation/eval_dashboard.py --server.address 127.0.0.1 --browser.gatherUsageStats false
"""

import sys

sys.dont_write_bytecode = True  # no __pycache__ files for the modules imported below

import pandas as pd  # noqa: E402  (the line above must come first)
import streamlit as st  # noqa: E402

from ceva_helper.topdesk import live_scores  # noqa: E402
from ceva_helper.topdesk import readonly_test as td  # noqa: E402
from run_evaluation import score_level  # noqa: E402

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
ALL_FROM = "2000-01-01"  # no date choice on the page: read every ticket from this day on
LEVELS = {"category": "Category", "subcategory": "Subcategory"}
START = (
    "uv run streamlit run research/evaluation/eval_dashboard.py "
    "--server.address 127.0.0.1 --browser.gatherUsageStats false"
)


def on_this_laptop() -> bool:
    """True when the page answers on this laptop only (server.address is a local address)."""
    return (st.get_option("server.address") or "") in LOCAL_HOSTS


def forget() -> None:
    """Empty the login boxes and drop the tickets' labels and counts."""
    for key in [k for k in st.session_state if str(k).startswith("live_")]:
        del st.session_state[key]


def read(base, user, token, text_mode, use_fake) -> dict:
    """Read and score in memory; keep labels and counts only (the tickets are dropped here).

    No date choice: every ticket created from ALL_FROM up to today, at most MAX_TICKETS.
    """
    cards, calls = live_scores.read_and_run(
        base, user, token, text_mode=text_mode, date_from=ALL_FROM, use_fake=use_fake
    )
    return {
        "frame": live_scores.labels_frame(cards),
        "counts": live_scores.field_counts(cards),
        "calls": calls,
        "fake": use_fake,
    }


def level_scores(frame: pd.DataFrame) -> tuple[int, dict]:
    """Coverage over all tickets read, and scores over the tickets with both saved labels."""
    scored = frame.dropna(subset=["truth_category", "truth_subcategory"])
    out = {}
    for level in LEVELS:
        coverage = frame[f"pred_{level}"].notna().mean() if len(frame) else float("nan")
        numbers, classes = (None, [])
        if not scored.empty:
            numbers, classes = score_level(scored[f"truth_{level}"], scored[f"pred_{level}"])
        out[level] = {"coverage": coverage, "numbers": numbers, "classes": classes}
    return len(scored), out


def pct(value) -> str:
    """A share as a percentage, or a dash when there is none."""
    return "-" if value is None or pd.isna(value) else f"{value:.1%}"


def show(note) -> None:
    """Draw the live view. note(key) draws the two-line chart note of the dashboard."""
    st.title("Model evaluation: live from TOPdesk")
    st.warning(
        "**Read-only, API data only.** Tickets are read with GET requests, scored in memory and "
        "never saved; no local data is used. Please do not take screenshots.",
        icon=":material/lock:",
    )
    if not on_this_laptop():
        st.error(
            f"The live view only runs when this page answers on this laptop only. Stop it and "
            f"start it with:  \n`{START}`",
            icon=":material/block:",
        )
        st.stop()

    with st.sidebar:
        st.subheader("Connect (read-only)")
        use_fake = st.checkbox("Use the made-up fake TOPdesk (rehearsal)", key="live_fake")
        base = st.text_input(
            "API address", placeholder="https://<host>/tas/api", disabled=use_fake, key="live_base"
        )
        user = st.text_input("Login name of the API account", disabled=use_fake, key="live_user")
        token = st.text_input(
            "Application token", type="password", disabled=use_fake, key="live_token"
        )
        text_mode = st.segmented_control(
            "Text mode",
            ["live", "export"],
            default="live",
            required=True,
            key="live_text_mode",
            help="live = text as it sits in TOPdesk; export = text like the anonymised export.",
        )
        st.caption(
            "API only: rules from the packaged rules file. No data folder, field models, "
            f"supplier list or draft. Reads every ticket up to today (at most "
            f"{live_scores.MAX_TICKETS})."
        )
        if st.button("Read the tickets", type="primary", icon=":material/download:"):
            try:
                with st.spinner("Reading the tickets and running the helper in memory"):
                    st.session_state["live_result"] = read(base, user, token, text_mode, use_fake)
            except td.StopError as error:
                st.error(error.message)
            except Exception as error:  # plain message only, never details
                st.error(f"Something went wrong ({type(error).__name__}). Nothing was changed.")
        st.button("Forget login and tickets", on_click=forget, icon=":material/delete:")

    res = st.session_state.get("live_result")
    if not res:
        st.info("Fill in the sidebar and press *Read the tickets*.", icon=":material/info:")
        st.stop()
    if res["fake"]:
        st.warning(
            "**Made-up tickets from the fake TOPdesk (rehearsal). These are not real results.**",
            icon=":material/science:",
        )

    frame = res["frame"]
    n_scored, levels = level_scores(frame)
    with st.container(horizontal=True):
        st.metric("Tickets read", len(frame), border=True)
        st.metric("With saved Category and Subcategory", n_scored, border=True)
        for level, name in LEVELS.items():
            st.metric(f"{name} coverage", pct(levels[level]["coverage"]), border=True)
        for level, name in LEVELS.items():
            numbers = levels[level]["numbers"]
            st.metric(
                f"{name} micro F1",
                pct(numbers["micro_f1"] if numbers else None),
                border=True,
                help="On the tickets the helper filled. Same rules as the recorded runs.",
            )
    st.caption(
        f"Read requests: {res['calls']} (all GET). Coverage is over all tickets read; F1, "
        f"precision and recall over the {n_scored} tickets with a saved Category and Subcategory."
    )
    if n_scored == 0:
        st.info(
            "These tickets have no saved Category and Subcategory in TOPdesk, so right, wrong and "
            "F1 cannot be computed yet. Coverage is shown.",
            icon=":material/info:",
        )

    class_tab, fields_tab = st.tabs(
        [":material/category: Per class", ":material/table_rows: All five fields"]
    )
    with class_tab, st.container(border=True):
        level = st.segmented_control(
            "Level",
            list(LEVELS),
            default="subcategory",
            required=True,
            format_func=LEVELS.get,
            key="live_level",
        )
        rows = pd.DataFrame(levels[level]["classes"])
        if rows.empty:
            st.info("No saved labels to score per class.")
        else:
            numbers = levels[level]["numbers"]
            st.caption(
                f"F1 on all scored tickets (empty = miss): {pct(numbers['micro_f1_incl_abstain'])}."
            )
            st.dataframe(
                rows.sort_values("support", ascending=False),
                hide_index=True,
                column_config={
                    "class_name": "Class",
                    "precision": st.column_config.NumberColumn("Precision", format="percent"),
                    "recall": st.column_config.NumberColumn("Recall", format="percent"),
                    "f1": st.column_config.NumberColumn("F1", format="percent"),
                    "support": st.column_config.NumberColumn("Support (saved tickets)"),
                },
                alt=f"Precision, recall, F1 and support per {level} class on the live tickets",
            )
        note("per_class")
    with fields_tab, st.container(border=True):
        st.dataframe(
            pd.DataFrame(res["counts"]),
            hide_index=True,
            alt="Proposed, right, wrong and empty per field on the live tickets",
        )
        note("live_fields")
