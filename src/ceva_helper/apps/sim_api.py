"""The tickets of the "TOPdesk view" and "Agent card" pages of ceva-app: read through the API.

The tickets are read with GET requests (the nine fields of --no-id, never the caller) and kept in
memory for this browser session only: the email text is needed to draw the page. Nothing is
written to disk, and "Forget login and tickets" empties it all. Each ticket is then run through
the helper's pipeline (clean email, kind, rules, template check, supplier) when it is shown, with
the trained Category / Subcategory model when ceva-train made one on this laptop, else with the
rules alone. No data folder is read: the rules come from the rules file in the package, and
there is no product history (it needs the earlier tickets of the export).
"""

import numpy as np
import pandas as pd
import streamlit as st

from ceva_helper.apps import sim_live
from ceva_helper.core import settings as core_settings
from ceva_helper.core.pipeline import clean_email, product_codes
from ceva_helper.topdesk import live_scores
from ceva_helper.topdesk import readonly_test as td

try:
    from ceva_helper.fields.field_model import FieldModel

    FIELD_MODEL_IMPORT_ERROR = ""
except ImportError as error:
    FieldModel, FIELD_MODEL_IMPORT_ERROR = None, str(error)

STATE = "api"  # the session key (after the page prefix) of the tickets read for these pages
# the saved TOPdesk value shown next to each proposal ("Agent chose"): column -> API field
SAVED = {
    "Category": "category",
    "Subcategory": "subcategory",
    "Call Type": "callType",
    "Operator Group": "operatorGroup",
    "Suppliers.SupplierID": "supplier",
}
EMPTY_COLUMNS = (
    "Completion Date",
    "Target date",
    "Duration",
    "External Number",
    "Closure Code",
    "Status",
)


def ticket_frame(tickets: list[dict], zero_code) -> pd.DataFrame:
    """One row per API ticket in the layout of the simulated TOPdesk that the pages draw.

    Columns the API does not give (target date, duration, closure code, ...) stay empty. The
    saved Category, Subcategory, Call Type, Operator Group and Supplier are what TOPdesk holds.
    """
    rows = []
    for inc in tickets:
        ticket, _notes = td.to_ticket(inc)
        body = clean_email(ticket["request"])["body"]
        row = {
            "Call Number": ticket["Call Number"],
            "Brief Description (Details)": str(inc.get("briefDescription") or ""),
            "Date/time of creation": ticket["created"],
            "created": ticket["created"],
            "request": ticket["request"],
            "n_ean": len(product_codes(body, zero_code)),
            "max_gap_days": np.nan,  # no product history through the API
        }
        for column, api in SAVED.items():
            row[column] = td.name_of(inc.get(api)).strip() or None
        row.update(dict.fromkeys(EMPTY_COLUMNS))
        rows.append(row)
    frame = pd.DataFrame(rows)
    frame["created"] = pd.to_datetime(frame["created"], errors="coerce")
    return frame.sort_values("created", kind="stable", ignore_index=True)


def read(**inputs) -> dict:
    """Read the tickets (GET only) and keep them, with the rules, in memory."""
    tickets, calls, lookups, zero_code, settings = live_scores.read_tickets(
        inputs["base"],
        inputs["user"],
        inputs["token"],
        text_mode=inputs["text_mode"],
        date_from=inputs["date_from"],
        date_to=inputs["date_to"],
        use_fake=inputs["use_fake"],
    )
    return {
        "inc": ticket_frame(tickets, zero_code),
        "lookups": lookups,
        "settings": settings,
        "calls": calls,
        "fake": inputs["use_fake"],
    }


def model_file():
    """The model that ceva-train made on this laptop, in the data folder (CEVA_DATA_DIR)."""
    return core_settings.SIM_DIR / "field_model.joblib"


@st.cache_resource
def _load_model(path, test_start, stamp):
    """The trained field model, or (None, why not). stamp (the file's change time) renews it."""
    if FieldModel is None:
        return None, f"The words model is off: {FIELD_MODEL_IMPORT_ERROR} (run uv sync)"
    return FieldModel.load(path, test_start)


def field_model(settings) -> tuple:
    """(model or None, note): the model made by ceva-train in this laptop's data folder."""
    path = model_file()
    stamp = path.stat().st_mtime if path.exists() else 0
    return _load_model(str(path), settings.get("test_start"), stamp)


def connected(inputs: dict) -> dict | None:
    """Draw the connect buttons; the tickets read so far, or None (the page then says so)."""
    sim_live.read_controls(
        inputs,
        read,
        STATE,
        "Reads the tickets through the API and runs the helper's pipeline on the one you look "
        f"at, with the trained model when there is one. At most {live_scores.MAX_TICKETS} "
        "tickets, kept in memory only; nothing is saved.",
    )
    state = st.session_state.get(f"{sim_live.KEY}{STATE}")
    if state is not None and state["inc"].empty:
        st.info("TOPdesk returned no tickets for these dates.", icon=":material/info:")
        return None
    if state is None:
        st.info(
            "Fill in the connect form in the sidebar and press *Read the tickets*. The tickets "
            "come from the TOPdesk API and are run through the pipeline here.",
            icon=":material/info:",
        )
    return state
