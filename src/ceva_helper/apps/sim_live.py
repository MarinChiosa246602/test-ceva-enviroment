"""API-only "Results on unseen tickets" of ceva-app: tickets from the TOPdesk API, nothing local.

The tickets are read with GET requests (the nine fields of --no-id, never the caller), the helper
runs on them in memory with the rules from the rules file, and only the saved and proposed
Category and Subcategory per ticket plus counts are kept: no ticket number, no text. No data
folder, field models, supplier list or draft is used, and nothing is written to disk.
"Forget login and tickets" empties it all.
"""

import os
from collections import Counter

import pandas as pd
import streamlit as st

from ceva_helper.apps.sim_dashboard import render_dashboard
from ceva_helper.apps.sim_scores import score_predictions
from ceva_helper.topdesk import live_scores
from ceva_helper.topdesk import readonly_test as td

KEY = "live_"  # every session key of this page starts with it, so forget() leaves the rest alone
METHOD = "Our rules alone"  # API only: no field models, so the rules are the only method


def forget() -> None:
    """Empty the login boxes and drop the tickets' labels and counts."""
    for key in [k for k in st.session_state if str(k).startswith(KEY)]:
        del st.session_state[key]


def rules_start() -> str:
    """The first day the rules did not learn from (YYYY-MM-DD), '' when the rules file lacks it."""
    try:
        _, _, settings = live_scores.load_rules_only()
    except Exception:  # a missing rules file is reported when the tickets are read
        return ""
    return str(settings.get("train_end") or settings.get("test_start") or "")


def saved_shapes(cards) -> list[dict]:
    """How each saved field comes back from TOPdesk, as counts: filled, empty, or not sent."""
    rows = []
    for field, api in td.COMPARE.items():
        shapes = Counter(td.saved_shape(c["inc"], api) for c in cards)
        rows.append(
            {
                "field": field,
                "filled": shapes["filled"],
                "empty in TOPdesk (null or no name)": shapes["null"] + shapes["empty name"],
                "not in TOPdesk's answer": shapes["missing"],
                "other": shapes["other"],
            }
        )
    return rows


def read(*, base, user, token, text_mode, use_fake, date_from, date_to) -> dict:
    """Read and score in memory; keep labels and counts only (the tickets are dropped here)."""
    cards, calls = live_scores.read_and_run(
        base,
        user,
        token,
        text_mode=text_mode,
        date_from=date_from,
        date_to=date_to,
        use_fake=use_fake,
    )
    frame = live_scores.labels_frame(cards)
    n_scored, levels = score_predictions(frame)
    days = [str(c["inc"].get("creationDate") or "")[:10] for c in cards]
    created = sorted(day for day in days if day)
    return {
        "res": {
            "n_unseen": len(frame),
            "n_scored": n_scored,
            "active_method": METHOD,
            "methods": {METHOD: {"levels": levels, "disagreements": None}},
            "note": "",
        },
        # labels and the creation day per ticket, for the history page: no number, no text
        "tickets": frame.assign(created=days),
        "counts": live_scores.field_counts(cards),
        "shapes": saved_shapes(cards),
        "created": (created[0], created[-1]) if created else ("", ""),
        "calls": calls,
        "fake": use_fake,
        "span": (date_from or "", date_to or ""),
    }


def connect_inputs() -> dict:
    """The connect form (read-only login, dates, text mode), drawn once for every page.

    The boxes are drawn on every page, so the login stays when you change page.
    """
    with st.sidebar:
        st.subheader("Connect (read-only)")
        # only the live API is offered; the tests switch the fake TOPdesk on with this variable
        rehearsal = os.environ.get("CEVA_APP_REHEARSAL") == "1"
        use_fake = rehearsal and st.checkbox(
            "Use the made-up fake TOPdesk (rehearsal)", key=f"{KEY}fake"
        )
        base = st.text_input(
            "API address",
            placeholder="https://<host>/tas/api",
            disabled=use_fake,
            key=f"{KEY}base",
        )
        user = st.text_input("Login name of the API account", disabled=use_fake, key=f"{KEY}user")
        token = st.text_input(
            "Application token", type="password", disabled=use_fake, key=f"{KEY}token"
        )
        col1, col2 = st.columns(2)
        date_from = col1.text_input(
            "Created from",
            value=rules_start(),
            placeholder="YYYY-MM-DD",
            disabled=use_fake,
            key=f"{KEY}from",
            help="Default: the day the rules stopped learning, so the tickets are unseen.",
        )
        date_to = col2.text_input(
            "Created to (optional)",
            placeholder="YYYY-MM-DD",
            disabled=use_fake,
            key=f"{KEY}to",
        )
        text_mode = st.segmented_control(
            "Text mode",
            ["live", "export"],
            default="live",
            required=True,
            key=f"{KEY}text_mode",
            help="live = text as it sits in TOPdesk; export = text like the anonymised export.",
        )
    return {
        "base": base,
        "user": user,
        "token": token,
        "text_mode": text_mode,
        "use_fake": use_fake,
        "date_from": (date_from or "").strip() or None,
        "date_to": (date_to or "").strip() or None,
    }


def read_controls(inputs: dict, do_read, state_key: str, caption: str) -> None:
    """The two buttons: read the tickets with do_read(**inputs) into session state, or forget."""
    with st.sidebar:
        st.caption(caption)
        if st.button("Read the tickets", type="primary", icon=":material/download:"):
            try:
                with st.spinner("Reading the tickets and running the helper in memory"):
                    st.session_state[f"{KEY}{state_key}"] = do_read(**inputs)
            except td.StopError as error:
                st.error(error.message)
            except Exception as error:  # plain message only, never details
                st.error(f"Something went wrong ({type(error).__name__}). Nothing was changed.")
        st.button("Forget login and tickets", on_click=forget, icon=":material/delete:")


def sidebar(inputs: dict) -> None:
    """The buttons of the Results and history pages (labels and counts only are kept)."""
    read_controls(
        inputs,
        read,
        "result",
        "API only: rules from the packaged rules file. No data folder, field models, "
        f"supplier list or draft. Reads at most {live_scores.MAX_TICKETS} tickets.",
    )


def _fields_tab(state: dict) -> None:
    """Proposed, right, wrong and empty per field, as counts."""
    with st.container(border=True):
        st.subheader("All five TOPdesk fields (live tickets)")
        st.dataframe(
            pd.DataFrame(state["counts"]),
            hide_index=True,
            width="stretch",
            alt="Proposed, right, wrong and empty per field on the live tickets",
        )
        first, last = state["created"]
        st.subheader("How the saved fields come back from TOPdesk")
        st.caption(
            f"Tickets created {first} to {last}. F1 needs a **filled** saved value: 'empty in "
            "TOPdesk' means the agent did not categorise the ticket; 'not in TOPdesk's answer' "
            "means the API account does not get that field."
        )
        st.dataframe(
            pd.DataFrame(state["shapes"]),
            hide_index=True,
            width="stretch",
            alt="Per field: how many saved values are filled, empty or not sent by TOPdesk",
        )


def show_live_results(inputs: dict) -> None:
    """Draw the F1 dashboard on tickets read through the TOPdesk API."""
    st.title("Model evaluation: live from TOPdesk")
    st.warning(
        "**Read-only, API data only.** Tickets are read with GET requests, scored in memory and "
        "never saved; no local data is used. Please do not take screenshots.",
        icon=":material/lock:",
    )
    sidebar(inputs)

    state = st.session_state.get(f"{KEY}result")
    if not state:
        st.info("Fill in the sidebar and press *Read the tickets*.", icon=":material/info:")
        return
    if state["fake"]:
        st.warning(
            "**Made-up tickets from the fake TOPdesk (rehearsal). These are not real results.**",
            icon=":material/science:",
        )
    res = state["res"]
    if res["n_unseen"] == 0:
        st.info("TOPdesk returned no tickets for these dates.", icon=":material/info:")
        return
    st.caption(
        f"{res['n_unseen']} tickets read ({state['calls']} GET requests; at most "
        f"{live_scores.MAX_TICKETS}, so a busy period may be cut off: narrow the dates). "
        "The helper uses only the rules, so there is one method. Coverage is over all tickets "
        "read; F1 is over the tickets with a saved label for that field."
    )
    render_dashboard(res, lambda: _fields_tab(state), unseen_label="Tickets read")
