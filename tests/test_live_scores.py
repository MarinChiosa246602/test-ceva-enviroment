"""API-only reading for the dashboard and the TOPdesk page (made-up fake TOPdesk, no client data)."""

import pandas as pd
import pytest

from ceva_helper.core import pipeline
from ceva_helper.lists import supplier_names
from ceva_helper.topdesk import live_scores
from ceva_helper.topdesk import readonly_test as td


@pytest.fixture(autouse=True)
def restore_text_mode(monkeypatch):
    """Reading switches the whole process to a text mode; put it back after each test."""
    monkeypatch.setattr(pipeline, "TEXT_MODE", "export")
    monkeypatch.setenv("CEVA_TEXT_MODE", "export")


@pytest.fixture
def no_local_data(monkeypatch):
    """Make every way to local data fail, so a test passes only if none of them is used."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("local data was read")

    monkeypatch.setattr(td, "load_store", refuse)
    monkeypatch.setattr(td, "load_field_model", refuse)
    monkeypatch.setattr(td, "load_supplier_names", refuse)
    monkeypatch.setattr(supplier_names, "load_supplier_names", refuse)  # the page imports it


def test_rules_come_from_the_rules_file_only(no_local_data):
    lookups, zero_code, settings = live_scores.load_rules_only()
    expected, file_settings = td.read_rules_file(td.rules_file())
    assert lookups == expected
    assert zero_code == file_settings.get("zero_code")


def test_reading_the_fake_topdesk_uses_no_local_data(no_local_data):
    cards, calls = live_scores.read_and_run(None, None, None, text_mode="live", use_fake=True)
    assert len(cards) == 120
    assert calls >= 2
    assert all(c["error"] is None for c in cards)


def test_labels_frame_holds_labels_only():
    cards, _ = live_scores.read_and_run(None, None, None, text_mode="live", use_fake=True)
    frame = live_scores.labels_frame(cards)
    assert list(frame.columns) == [
        "truth_category",
        "truth_subcategory",
        "pred_category",
        "pred_subcategory",
    ]
    numbers = {str(c["inc"].get("number")) for c in cards}
    assert not numbers & set(frame.stack().astype(str))


def card(saved_cat, saved_sub, prop_cat, prop_sub):
    inc = {
        "number": "M-1",
        "category": None if saved_cat is None else {"id": "1", "name": saved_cat},
        "subcategory": None if saved_sub is None else {"id": "2", "name": saved_sub},
    }
    proposals = {}
    if prop_cat:
        proposals["Category"] = (prop_cat, "rule")
    if prop_sub:
        proposals["Subcategory"] = (prop_sub, "rule")
    return {"inc": inc, "result": {"proposals": proposals}, "error": None}


def test_proposals_take_topdesks_spelling_and_empty_is_na():
    cards = [
        card("2. Receiving", "Missende items", "2. receiving ", "Missende items"),
        card(None, None, "1. Voorraadcheck", None),
    ]
    frame = live_scores.labels_frame(cards)
    assert frame.loc[0, "pred_category"] == "2. Receiving"
    assert pd.isna(frame.loc[1, "truth_category"])
    assert pd.isna(frame.loc[1, "pred_subcategory"])
    assert frame.loc[1, "pred_category"] == "1. Voorraadcheck"


def test_field_counts_add_up_on_the_fake_topdesk():
    cards, _ = live_scores.read_and_run(None, None, None, text_mode="live", use_fake=True)
    for row in live_scores.field_counts(cards):
        assert row["tickets"] == 120
        assert row["right"] + row["wrong"] + row["empty"] <= row["saved in TOPdesk"]


def test_the_topdesk_page_with_api_only_reads_no_local_data(monkeypatch, no_local_data):
    from streamlit.testing.v1 import AppTest

    from ceva_helper.core.settings import PACKAGE_DIR

    monkeypatch.setenv("CEVA_API_ONLY", "1")
    page = str(PACKAGE_DIR / "apps" / "topdesk_page.py")
    at = AppTest.from_file(page, default_timeout=120).run()
    boxes = {c.label: c for c in at.checkbox}
    assert boxes["Field models (only if CEVA agreed)"].disabled
    assert boxes["Draft message (only with CEVA's OK)"].disabled
    at.checkbox(key="use_fake").check().run()
    next(b for b in at.button if b.label == "Read the tickets").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]
    assert any("Tickets read: 120" in c.value for c in at.caption)


def test_login_parts_drop_the_spaces_a_paste_adds_and_refuse_empty():
    pasted = "abcde-fghij" + chr(10)  # a token pasted with its line end
    assert live_scores.login_parts(" reader ", pasted) == ("reader", "abcde-fghij")
    with pytest.raises(td.StopError, match="must not be empty"):
        live_scores.login_parts("reader", "   ")
