"""The API tickets of the TOPdesk view: one row per ticket in the layout the pages draw."""

import pandas as pd

from ceva_helper.apps import sim_api

BODY = "Type verzoek: Hermetingsverzoek\nLocatie: BFC\nEAN: ITEM000000001\nGraag opnieuw meten.\n"


def incident(number, day, category=None):
    return {
        "number": number,
        "briefDescription": f"Subject {number}",
        "request": BODY,
        "creationDate": f"2026-07-{day:02d}T10:00:00.000+0000",
        "category": {"name": category} if category else None,
        "subcategory": {"name": "Hermeting"} if category else None,
        "callType": None,
        "operatorGroup": {"name": "BFC"},
        "supplier": None,
    }


def test_each_ticket_becomes_one_row_with_its_saved_fields_and_oldest_first():
    frame = sim_api.ticket_frame(
        [incident("M2", 9, "2. Receiving"), incident("M1", 3)], zero_code="ITEM000783409"
    )
    assert list(frame["Call Number"]) == ["M1", "M2"]  # oldest first
    assert frame.loc[1, "Category"] == "2. Receiving"
    assert frame.loc[1, "Subcategory"] == "Hermeting"
    assert frame.loc[0, "Category"] is None and frame.loc[0, "Suppliers.SupplierID"] is None
    assert frame.loc[0, "Operator Group"] == "BFC"
    assert frame["Brief Description (Details)"].tolist() == ["Subject M1", "Subject M2"]
    assert "Graag opnieuw meten" in frame.loc[0, "request"]
    assert pd.api.types.is_datetime64_any_dtype(frame["created"])
    assert frame["n_ean"].tolist() == [1, 1]
    assert frame["max_gap_days"].isna().all()  # no product history through the API


def test_a_ticket_without_a_readable_date_is_kept_with_no_date():
    bad = incident("M3", 1) | {"creationDate": "not a date"}
    frame = sim_api.ticket_frame([bad, incident("M1", 3)], zero_code=None)
    assert len(frame) == 2 and frame["created"].isna().sum() == 1
