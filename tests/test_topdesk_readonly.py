"""Tests for the read-only TOPdesk test (topdesk/readonly_test.py) and the fake server.

Only MADE-UP data is used here: a made-up helper store built in a temporary folder, and the
made-up fake TOPdesk on 127.0.0.1 (topdesk/fake_server.py). No CEVA data is read and
no real TOPdesk is contacted.
"""

import builtins
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from ceva_helper.core import pipeline
from ceva_helper.core.settings import PACKAGE_DIR
from ceva_helper.lists import supplier_names
from ceva_helper.topdesk import fake_server as fake
from ceva_helper.topdesk import readonly_test as tool

ROOT = Path(__file__).resolve().parent.parent  # the code folder (the one with pyproject.toml)
SOURCE = (PACKAGE_DIR / "topdesk" / "readonly_test.py").read_text(encoding="utf-8")
LOOKUPS = {
    "category": {
        "hermeting": "Cat Meten",
        "missende items": "Cat Inbound",
        "voorraadcontrole": "Cat Voorraad",
    },
    "subcategory": {"hermeting": "Sub Afmeting"},
    "site": {"BFC1": "BFC1", "BFC2": "BFC2", "BFCXL": "BFC XL"},
}
WINDOW = ("2030-01-01T00:00:00Z", "2030-02-01T00:00:00Z")
FIRST_EMAIL = (
    "01-01-2030 9:00 PERSON_1:\n"
    "Onderwerp: Made-up request\n"
    "Type verzoek: Hermeting\n"
    "Locatie: BFC2\n"
    "Seller ID: 100042\n"
    "Graag meten ITEM000000111\n"
    "Met vriendelijke groet,\n"
    "PERSON_1"
)
REPLY = "02-01-2030 10:30 OPERATOR_3:\nWe kijken ernaar.\nMet vriendelijke groet,\nOPERATOR_3"
RIGHT = {
    "Category": "Cat Meten",
    "Subcategory": "Sub Afmeting",
    "Operator Group": "BFC 2",  # 'Locatie: BFC2' is compound 'BFC 2' in CEVA's warehouse list
    "Call Type": "LVB",
    "Supplier": "100042-r",
}


def proposals(text, brief=None, entry="oldest"):
    """Clean a made-up text the way the tool does and return the helper's proposals."""
    ticket, _notes = tool.to_ticket(
        {"number": "M0000 0001", "request": text, "briefDescription": brief}, entry
    )
    result = pipeline.run(ticket, LOOKUPS, {}, None)
    return {k: v[0] for k, v in result["proposals"].items()}


def saved(**names):
    """A made-up ticket with saved values, shaped like TOPdesk sends it."""
    return {api: {"id": "made-up", "name": name} for api, name in names.items()}


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A made-up helper store in a temporary data folder; the tool is pointed at it."""
    sim = tmp_path / "data" / "10 Simulated TOPdesk (Plan B)"
    sim.mkdir(parents=True)
    db = sqlite3.connect(sim / "helper_store.sqlite")
    for name, key in (("category", "e_type"), ("subcategory", "e_type"), ("site", "e_location")):
        db.execute(f"CREATE TABLE lookup_{name} ({key} TEXT, value TEXT, share REAL, count INT)")
        db.executemany(
            f"INSERT INTO lookup_{name} VALUES (?, ?, 1.0, 9)",  # noqa: S608  (fixed names)
            list(LOOKUPS[name].items()),
        )
    db.execute("CREATE TABLE settings (zero_code TEXT, train_end TEXT, test_start TEXT)")
    db.execute("INSERT INTO settings VALUES ('ITEM000000249', '2026-07-01', '2026-07-01')")
    db.commit()
    db.close()
    monkeypatch.setattr(tool, "SIM_DIR", sim)
    # no supplier list, so a filled lists/suppliers.py on this laptop does not change the counts
    monkeypatch.delenv("CEVA_SUPPLIER_FILE", raising=False)
    monkeypatch.setattr(supplier_names, "supplier_dict", lambda: ({}, ""))
    monkeypatch.setattr(supplier_names, "DEFAULT_FILE", tmp_path / "no supplier list.xlsx")
    # main() sets the switch; these two lines make pytest put everything back afterwards
    monkeypatch.setattr(pipeline, "TEXT_MODE", "export")
    monkeypatch.setenv("CEVA_TEXT_MODE", "export")
    return sim


@pytest.fixture
def server():
    """The made-up fake TOPdesk with 23 tickets, stopped after the test."""
    srv = fake.FakeTopdesk("export", LOOKUPS, count=23).start()
    yield srv
    srv.stop()


@pytest.fixture
def no_writing(monkeypatch):
    """Make every attempt to open a file for writing fail the test."""
    real = builtins.open

    def guarded(file, mode="r", *args, **kwargs):
        if any(letter in str(mode) for letter in "wax+"):
            raise AssertionError(f"the tool tried to open a file for writing (mode {mode})")
        return real(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded)
    monkeypatch.setattr(io, "open", guarded)


def listing(*folders):
    """Every file under the folders with its size, to see that nothing was added or changed."""
    return sorted(
        (str(p), p.stat().st_size)
        for folder in folders
        for p in Path(folder).rglob("*")
        if p.is_file()
    )


def table_row(text, field, title="FIXED RULES ONLY"):
    """The numbers of one field in the counts table that follows the title."""
    after = text.split(title, 1)[1]
    line = next(x for x in after.splitlines() if x.strip().startswith(field + "  "))
    return line.split()[len(field.split()) :]


# ---------------------------------------------------------------- cleaning the text
def test_windows_line_ends_are_fixed():
    text, notes = tool.normalise(FIRST_EMAIL.replace("\n", "\r\n"))
    assert "\r" not in text
    assert "line ends" in notes
    assert proposals(FIRST_EMAIL.replace("\n", "\r\n")) == RIGHT


def test_html_becomes_plain_lines():
    html = (
        "<html><body><p>Onderwerp:&nbsp;Made-up request</p><div>Type verzoek: Hermeting</div>"
        "<p>Locatie: BFC2<br/>Seller ID: 100042</p>"
        "<table><tr><td>Vraag:</td><td>meten &amp; wegen ITEM000000111</td></tr></table></body></html>"
    )
    text, notes = tool.normalise(html)
    assert "html" in notes
    assert "<" not in text
    assert "Vraag: meten & wegen ITEM000000111" in text.splitlines()
    assert proposals(html) == RIGHT


def test_plain_text_with_an_angle_bracket_is_not_treated_as_html():
    text, notes = tool.normalise("Aantal < 5 en > 2\nType verzoek: Hermeting\n")
    assert "html" not in notes
    assert "Aantal < 5 en > 2" in text


@pytest.mark.parametrize("order", ["reply on top", "oldest on top"])
def test_the_oldest_email_is_used_whatever_the_order(order):
    text = REPLY + "\n" + FIRST_EMAIL if order == "reply on top" else FIRST_EMAIL + "\n" + REPLY
    cleaned, notes = tool.normalise(text)
    assert "several emails" in notes
    assert cleaned.startswith("01-01-2030 9:00 PERSON_1:")
    assert "We kijken ernaar" not in cleaned
    assert proposals(text) == RIGHT
    assert proposals(text, entry="newest") == {}
    assert tool.normalise(text, entry="whole")[0] == text


def test_subject_line_is_added_after_the_header_only_when_missing():
    no_subject = FIRST_EMAIL.replace("Onderwerp: Made-up request\n", "")
    text, notes = tool.normalise(no_subject, "RE:  Made-up\nrequest")
    assert "subject added" in notes
    assert text.splitlines()[:2] == ["01-01-2030 9:00 PERSON_1:", "Onderwerp: RE: Made-up request"]
    assert pipeline.clean_email(text)["subject"] == "RE: Made-up request"
    same, notes = tool.normalise(FIRST_EMAIL, "Another subject")
    assert same == FIRST_EMAIL
    assert "subject added" not in notes
    assert tool.normalise("Hallo\n", None) == ("Hallo\n", set())


@pytest.mark.parametrize("request_text", [None, float("nan"), 12, ""])
def test_a_missing_request_text_does_not_crash(request_text):
    ticket, notes = tool.to_ticket({"number": "M0000 0002", "request": request_text})
    assert ticket["request"] == ""
    assert ("no text" in notes) == (request_text != "")
    assert pipeline.run(ticket, LOOKUPS, {}, None)["proposals"] == {}


def test_creation_date_becomes_dutch_time_without_a_zone():
    assert tool.to_timestamp("2030-01-01T08:00:00Z") == pd.Timestamp("2030-01-01 09:00")
    assert tool.to_timestamp("2030-07-01T08:00:00Z") == pd.Timestamp("2030-07-01 10:00")
    assert tool.to_timestamp("2030-01-01T08:00:00.000+0000") == pd.Timestamp("2030-01-01 09:00")
    assert tool.to_timestamp("2030-01-01T08:00:00").tzinfo is None
    for bad in (None, "", "  ", "not a date", 5):
        assert tool.to_timestamp(bad) is pd.NaT


def test_ticket_has_the_three_keys_the_helper_reads():
    inc = {"number": "M0000 0003", "request": FIRST_EMAIL, "creationDate": "2030-01-01T08:00:00Z"}
    ticket, notes = tool.to_ticket(inc)
    assert set(ticket) == {"Call Number", "request", "created"}
    assert ticket["created"].tzinfo is None
    assert notes == set()
    assert "date not readable" in tool.to_ticket({"request": "x"})[1]


# ---------------------------------------------------------------- comparing
def test_saved_names_are_read_from_every_empty_shape():
    assert tool.name_of({"id": "x", "name": "Cat Meten"}) == "Cat Meten"
    for empty in (None, {}, {"id": "x"}, {"name": None}, {"name": ""}, "text", 3):
        assert tool.name_of(empty) == ""
    assert tool.saved_shape({}, "category") == "missing"
    assert tool.saved_shape({"category": None}, "category") == "null"
    assert tool.saved_shape({"category": {"name": " "}}, "category") == "empty name"
    assert tool.saved_shape({"category": {"name": "A"}}, "category") == "filled"
    assert tool.norm("  BFC   xl ") == "bfc xl"


def test_compare_gives_right_wrong_empty_and_no_saved():
    result = {
        "proposals": {
            "Category": ("Cat Meten", "rule", "line"),
            "Call Type": ("LVB", "rule", "line"),
            "Operator Group": ("BFC XL", "rule", "line"),
            "Supplier": ("9001", "rule", "line"),
        },
        "choices": {},
    }
    inc = saved(
        category="cat  METEN",
        subcategory="Sub Afmeting",
        callType="Own",
        supplier="9001 Made-up supplier",
    )
    row = tool.compare(result, inc)
    assert row["out"] == {
        "Category": "right",
        "Subcategory": "empty",
        "Call Type": "wrong",
        "Operator Group": "no saved",
        "Supplier": "wrong",
    }
    assert row["number in name"] is True
    assert row["proposed"]["Operator Group"] is True
    assert tool.compare(result, saved(supplier="19001 Made-up"))["number in name"] is False


def test_two_choices_are_counted_apart():
    result = {"proposals": {}, "choices": {"Category": ["Cat Meten", "Cat Inbound"], "pairs": []}}
    row = tool.compare(result, saved(category="Cat Inbound"))
    assert row["out"]["Category"] == "choices"
    assert row["among"]["Category"] is True
    counts = tool.tally([row, tool.compare(result, saved(category="Cat Voorraad"))])["Category"]
    assert (counts["choices"], counts["among"], counts["right"], counts["proposed"]) == (2, 1, 0, 0)


def test_table_columns_add_up_to_the_tickets(store, server):
    reader = tool.Reader(server.base_url, server.user, server.token)
    tickets, _info = tool.list_tickets(reader, *WINDOW, 100, 500)
    res = tool.run_helper(tickets, LOOKUPS, "ITEM000000249", {"train_end": "2026-07-01"})
    for counts in tool.tally(res["rules"]).values():
        parts = ("right", "wrong", "empty", "choices", "no saved")
        assert sum(counts[p] for p in parts) == counts["tickets"] == 23
    assert tool.tally(res["rules"])["Subcategory"]["right"] > 0
    assert tool.tally(res["rules"])["Category"]["wrong"] > 0
    assert res["errors"] == Counter()
    assert sum(res["inside"]) == 0


def test_tickets_from_the_learning_period_are_counted_apart():
    inc = {"request": FIRST_EMAIL, "creationDate": "2026-03-01T08:00:00Z"}
    later = {"request": FIRST_EMAIL, "creationDate": "2026-11-12T08:00:00Z"}
    res = tool.run_helper([inc, later], LOOKUPS, None, {"train_end": "2026-07-01"})
    assert res["inside"] == [True, False]


def test_errors_are_counted_by_type_and_never_show_text(monkeypatch, capsys):
    def crash(*args, **kwargs):
        raise ValueError("SECRET ticket text")

    monkeypatch.setattr(pipeline, "run", crash)
    res = tool.run_helper([{"request": FIRST_EMAIL}], LOOKUPS, None, {})
    assert res["errors"] == Counter({"rules: ValueError": 1})
    tool.print_results(res, [{"request": FIRST_EMAIL}], True, False)
    out = capsys.readouterr().out
    assert "rules: ValueError" in out
    assert "SECRET" not in out


def test_field_model_results_are_counted_next_to_the_rules():
    class StubModel:
        """Stands in for the field models: always disagrees with the rule on the Category."""

        note = "the words model worked alone"

        def apply(self, props, parts, form):
            props = {k: v for k, v in props.items() if k not in ("Category", "Subcategory")}
            return props, {"Category": ["Cat Meten", "Cat Inbound"], "Subcategory": []}, {}

    inc = {"request": FIRST_EMAIL, **saved(category="Cat Meten", callType="LVB")}
    res = tool.run_helper([inc], LOOKUPS, None, {}, field_model=StubModel())
    assert res["rules"][0]["out"]["Category"] == "right"
    assert res["models"][0]["out"]["Category"] == "choices"
    assert res["models"][0]["among"]["Category"] is True
    assert res["models"][0]["out"]["Call Type"] == "right"
    assert res["model notes"] == 1


# ---------------------------------------------------------------- the shape check
def test_shape_of_made_up_texts():
    export = tool.shape_of({"request": FIRST_EMAIL, "briefDescription": "x"})
    assert "ITEM codes" in export
    assert "  sender is a PERSON, NAME or OPERATOR token" in export
    assert "Type verzoek line" in export
    assert "short description filled" in export
    live = tool.shape_of(
        {"request": "01-01-2030 9:00 Made-up Sender:\r\n8710000000017 en 2950000000011\r\n"}
    )
    assert {
        "Windows line ends",
        "  sender is something else (a name or a mailbox)",
        "13-digit numbers (not bol SKUs)",
        "bol SKU numbers (29500...)",
    } <= live
    assert "ITEM codes" not in live
    assert "more than one header line (several emails)" in tool.shape_of(
        {"request": REPLY + "\n" + FIRST_EMAIL}
    )
    assert tool.shape_of({"request": None}) == set()
    assert "HTML tags" in tool.shape_of({"request": "<p>Type verzoek: Hermeting</p>"})
    assert "Type verzoek line" in tool.shape_of({"request": "<p>Type verzoek: Hermeting</p>"})
    assert set(export) <= set(tool.SHAPE_ROWS)


def test_advice_follows_the_counts():
    sender_code = "  sender is a PERSON, NAME or OPERATOR token"
    other = "  sender is something else (a name or a mailbox)"
    ean = "13-digit numbers (not bol SKUs)"
    assert (
        tool.advise_mode(Counter({"ITEM codes": 90, sender_code: 95, other: 5, ean: 3})) == "export"
    )
    assert tool.advise_mode(Counter({"ITEM codes": 0, ean: 80, other: 90})) == "live"
    assert tool.advise_mode(Counter({"ITEM codes": 90, sender_code: 10, other: 80})) == "live"
    assert tool.advise_mode(Counter()) == "export"


# ---------------------------------------------------------------- the address
def test_only_https_or_this_laptop_is_accepted():
    assert (
        tool.check_base_url("https://made-up.example/tas/api/") == "https://made-up.example/tas/api"
    )
    assert tool.check_base_url("http://127.0.0.1:8080/tas/api") == "http://127.0.0.1:8080/tas/api"
    assert tool.check_base_url("http://localhost:8080/tas/api") == "http://localhost:8080/tas/api"
    for bad in (
        "http://made-up.example/tas/api",
        "ftp://made-up.example/tas/api",
        "made-up.example/tas/api",
        "https://user:secret@made-up.example/tas/api",
        "https://made-up.example/tas/api?x=1",
    ):
        with pytest.raises(tool.StopError) as stop:
            tool.check_base_url(bad)
        assert stop.value.code == 4


# ---------------------------------------------------------------- reading from the fake TOPdesk
def test_paging_reads_every_ticket_once(server):
    reader = tool.Reader(server.base_url, server.user, server.token)
    tool.login_check(reader)
    tickets, info = tool.list_tickets(reader, *WINDOW, 5, 500)
    assert len(tickets) == 23
    assert len({t["id"] for t in tickets}) == 23
    assert info["pages"] == 5  # four answers with 206, the last one with 200
    assert info["read twice"] == 0
    dates = [t["creationDate"] for t in tickets]
    assert dates == sorted(dates)
    assert dates[0].endswith("Z")
    starts = [p["pageStart"] for m, path, p in server.seen if path.endswith("/incidents")]
    assert starts == ["0", "5", "10", "15", "20"]


def test_caller_is_never_asked_and_never_kept(server):
    reader = tool.Reader(server.base_url, server.user, server.token)
    tickets, _info = tool.list_tickets(reader, *WINDOW, 10, 500)
    asked = [p["fields"] for m, path, p in server.seen if path.endswith("/incidents")]
    assert asked and all(fields == ",".join(tool.asked_names(tool.FIELDS)) for fields in asked)
    assert "caller" not in tool.FIELDS
    assert all("caller" not in fields.lower() for fields in asked)
    assert all(set(t) <= set(tool.FIELDS) for t in tickets)
    assert any("caller" in inc for inc in server.incidents)  # the fake server does have callers
    paths = {path for m, path, p in server.seen}
    assert paths == {"/tas/api/incidents"}  # no single ticket, no requests, no actions


def test_only_read_requests_reach_the_server(server):
    reader = tool.Reader(server.base_url, server.user, server.token)
    tool.login_check(reader)
    tool.label_check(reader, LOOKUPS)
    tool.list_tickets(reader, *WINDOW, 10, 500)
    assert {method for method, path, p in server.seen} == {"GET"}
    assert all("supplier" not in path for method, path, p in server.seen)


def test_the_limit_stops_the_reading(server):
    reader = tool.Reader(server.base_url, server.user, server.token)
    tickets, info = tool.list_tickets(reader, *WINDOW, 5, 12)
    assert len(tickets) == 12
    # never more tickets are asked than the limit still allows: the last page is made smaller
    sizes = [p["pageSize"] for m, path, p in server.seen if path.endswith("/incidents")]
    assert sizes == ["5", "5", "2"]
    assert info["over the limit"] == 0
    assert info["stopped at the limit"] == 1
    assert info["stopped at the page cap"] == 0


def test_an_empty_window_gives_no_tickets(server):
    reader = tool.Reader(server.base_url, server.user, server.token)
    tickets, info = tool.list_tickets(reader, "2031-01-01T00:00:00Z", "2031-01-02T00:00:00Z", 5, 50)
    assert tickets == []
    assert info["pages"] == 1


def test_a_wrong_token_gives_plain_advice_and_exit_code_2(server):
    reader = tool.Reader(server.base_url, server.user, "wrong-made-up-token")
    assert reader.get("/incidents/call_types") == (401, None)
    with pytest.raises(tool.StopError) as stop:
        tool.login_check(reader)
    assert stop.value.code == 2
    assert "401" in stop.value.message
    assert "wrong-made-up-token" not in stop.value.message


def test_no_permission_gives_exit_code_2():
    srv = fake.FakeTopdesk("export", LOOKUPS, count=5, forbid=True).start()
    try:
        reader = tool.Reader(srv.base_url, srv.user, srv.token)
        tool.login_check(reader)  # the labels are readable, the tickets are not
        with pytest.raises(tool.StopError) as stop:
            tool.list_tickets(reader, *WINDOW, 5, 50)
    finally:
        srv.stop()
    assert stop.value.code == 2
    assert "403" in stop.value.message


@pytest.mark.parametrize("drop_extra", [False, True])
def test_the_run_stops_when_topdesk_sends_a_caller_anyway(drop_extra, capsys):
    srv = fake.FakeTopdesk("export", LOOKUPS, count=23, all_fields=True).start()
    try:
        reader = tool.Reader(srv.base_url, srv.user, srv.token)
        with pytest.raises(tool.StopError) as stop:
            tool.list_tickets(reader, *WINDOW, 5, 50, drop_extra)
    finally:
        srv.stop()
    assert stop.value.code == 3
    assert reader.calls == 1  # the stop comes after the first page, no next page is asked
    out = capsys.readouterr().out
    assert "caller" in out  # the NAME of the extra field is shown
    assert "Made-up Caller" not in out  # its content never


def test_an_extra_field_that_is_not_a_caller_can_be_dropped():
    class StubReader:
        local = True

        def get(self, path, params=None):
            return 200, [{"id": "1", "request": "x", "status": "firstLine"}]

    with pytest.raises(tool.StopError):
        tool.list_tickets(StubReader(), *WINDOW, 5, 50)
    tickets, info = tool.list_tickets(StubReader(), *WINDOW, 5, 50, drop_extra=True)
    assert tickets == [{"id": "1", "request": "x"}]
    assert info["tickets with extra fields"] == 1


def test_a_ticket_read_twice_is_kept_once_and_an_endless_server_is_stopped():
    class Twice:
        local = True
        pages = [
            (206, [{"id": "a"}, {"id": "b"}]),
            (206, [{"id": "b"}, {"id": "c"}]),
            (200, [{"id": "d"}]),
        ]

        def get(self, path, params=None):
            return self.pages.pop(0)

    tickets, info = tool.list_tickets(Twice(), *WINDOW, 2, 50)
    assert [t["id"] for t in tickets] == ["a", "b", "c", "d"]
    assert info["read twice"] == 1

    class Endless:
        local = True
        calls = 0

        def get(self, path, params=None):
            self.calls += 1
            return 206, [{"id": "same"}]

    endless = Endless()
    tickets, _info = tool.list_tickets(endless, *WINDOW, 10, 30)
    assert len(tickets) == 1
    assert endless.calls <= 5


def test_label_check_prints_counts_only(server, capsys):
    reader = tool.Reader(server.base_url, server.user, server.token)
    tool.label_check(reader, LOOKUPS)
    out = capsys.readouterr().out
    assert re.search(r"Category\s+3\s+3\s+3", out)
    # our labels: the 3 learned site labels plus the compounds of CEVA's warehouse list (9 with
    # the list as handed over; counted, so a new row does not break this test); TOPdesk
    # (made-up) has BFC1, BFC2 and BFC XL
    ours = len(set(LOOKUPS["site"].values()) | set(pipeline.WAREHOUSE_SPELLINGS.values()))
    assert re.search(rf"Operator Group\s+3\s+{ours}\s+3", out)
    assert "Cat Meten" not in out


def test_the_page_forgets_the_login_boxes_too():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(PACKAGE_DIR / "apps" / "topdesk_page.py"), default_timeout=60).run()
    at.text_input(key="login_name").input("made-up-reader")
    at.text_input(key="api_token").input("made-up-token").run()
    assert at.text_input(key="api_token").value == "made-up-token"
    forget = next(b for b in at.button if b.label == "Forget login and tickets")
    forget.click().run()
    assert not at.exception
    assert at.text_input(key="login_name").value == ""
    assert at.text_input(key="api_token").value == ""


def test_the_fake_server_alone_saves_the_labels_of_the_rules_file(monkeypatch):
    monkeypatch.delenv("CEVA_RULES_FILE", raising=False)
    lookups = fake.rules_lookups()
    assert set(lookups) == {"category", "subcategory", "site"}
    assert lookups["category"] and lookups["site"]
    monkeypatch.setenv("CEVA_RULES_FILE", str(ROOT / "no rules file.json"))
    assert fake.rules_lookups() is None  # then the made-up labels


def test_fake_server_refuses_other_requests_and_bad_parameters(server):
    import urllib.error
    import urllib.request

    req = urllib.request.Request(  # noqa: S310  (the made-up server on 127.0.0.1)
        server.base_url + "/incidents", method="POST", data=b"{}"
    )
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(req, timeout=10)  # noqa: S310
    assert refused.value.code == 405
    reader = tool.Reader(server.base_url, server.user, server.token)
    assert reader.get("/incidents", {"pageSize": 0})[0] == 400
    assert reader.get("/incidents", {"query": "caller.name==x"})[0] == 400
    assert reader.get("/nothing")[0] == 404
    status, data = reader.get("/incidents", {"pageSize": 2})
    assert status == 206
    assert "caller" in data[0]  # without 'fields' the whole ticket comes, as in TOPdesk
    assert data[0]["creationDate"].endswith("+0000")  # the old date format without dateFormat


# ---------------------------------------------------------------- the source: read only, no files
def test_source_has_one_way_to_talk_and_it_only_reads():
    for word in ("POST", "PUT", "PATCH", "DELETE"):
        assert word not in SOURCE
    assert SOURCE.count('method="GET"') == 1
    assert SOURCE.count("urllib.request.Request(") == 1
    assert SOURCE.count("_opener.open(") == 1
    assert "urlopen" not in SOURCE
    assert "data=" not in SOURCE
    for path in (
        "/incidents/id",
        "/incidents/number",
        "/requests",
        "/actions",
        "/progresstrail",
        "/attachments",
        "/suppliers",
        "callers/lookup",
        "operators/lookup",
    ):
        assert path not in SOURCE


def test_source_has_no_way_to_write_a_file():
    for word in (
        "to_csv",
        "to_parquet",
        "to_excel",
        "to_json",
        "write_text",
        "write_bytes",
        "logging",
        "pickle",
        "json.dump",
        "open(",
        "streamlit",
        "import draft",
        "from draft",
        "ceva_helper.draft",
        "draft import",
        "VectorCache",
    ):
        assert word not in SOURCE.replace("_opener.open(", "")
    # the field models are imported in one place only, behind the --field-models option
    assert SOURCE.count("field_model import") == 1
    assert "    from ceva_helper.fields.field_model import FieldModel" in SOURCE
    assert SOURCE.index("sys.dont_write_bytecode = True") < SOURCE.index("import pandas")


# ---------------------------------------------------------------- the whole dry run
def test_dry_run_prints_counts_and_no_ticket_text(store, no_writing, capsys):
    before = listing(store.parent)
    assert tool.main(["--dry-run", "--page-size", "50", "--labels"]) == 0
    out = capsys.readouterr().out
    assert listing(store.parent) == before  # no journal, no cache, nothing new
    assert "FIXED RULES ONLY" in out
    assert "FIELD MODELS" not in out
    assert "Field models: off. Draft message: off." in out
    assert "Tickets read: 120 in 3 page(s)" in out
    assert "Errors: 0" in out
    assert table_row(out, "Category")[0] == "120"
    for pattern in (
        r"M0000",
        r"ITEM\d",
        r"PERSON_\d",
        r"OPERATOR_\d",
        r"Made-up [A-Za-z]",
        r"Kunnen",
        r"\d{6,}",
        r"@",
        r"Cat Meten",
        r"Leverancier",
        r"Seller ID",
    ):
        assert not re.search(pattern, out), pattern


@pytest.mark.parametrize(
    ("shape", "mode"),
    [
        ("export", "export"),
        ("live", "live"),
        ("html", "export"),
        ("crlf", "export"),
        ("mixed", "export"),
        ("export", "live"),
        ("mixed", "live"),
    ],
)
def test_every_shape_gives_the_same_field_counts(store, no_writing, capsys, shape, mode):
    assert tool.main(["--dry-run", "--dry-run-shape", shape, "--text-mode", mode]) == 0
    out = capsys.readouterr().out
    assert f"Text mode: {mode}." in out
    # tickets, proposed, right, wrong, empty, no saved value
    assert table_row(out, "Category")[:6] == ["120", "99", "79", "10", "21", "10"]
    assert table_row(out, "Call Type")[:6] == ["120", "109", "99", "0", "11", "10"]
    assert table_row(out, "Supplier")[:6] == ["120", "99", "79", "10", "11", "20"]
    assert re.search(r"at least one product code found\s+119", out)
    assert "Errors: 0" in out


def test_live_text_read_in_export_mode_loses_products_and_kinds(store, capsys):
    assert tool.main(["--dry-run", "--dry-run-shape", "live"]) == 0
    out = capsys.readouterr().out
    assert "Advice: --text-mode live." in out
    assert "Consider running again with --text-mode live" in out
    assert re.search(r"at least one product code found\s+0", out)
    assert re.search(r"Warehouse or system mailbox\s+119", out)
    assert table_row(out, "Category")[:4] == ["120", "99", "79", "10"]  # the fields do not change


def test_shape_only_stops_before_the_helper(store, no_writing, capsys, monkeypatch):
    def must_not_run(*args, **kwargs):
        raise AssertionError("the helper ran")

    monkeypatch.setattr(pipeline, "run", must_not_run)
    assert tool.main(["--dry-run", "--shape-only"]) == 0
    out = capsys.readouterr().out
    assert "Advice: --text-mode export." in out
    assert "FIXED RULES" not in out


def test_dry_run_as_a_program_writes_no_file(store, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    # PYTHONDONTWRITEBYTECODE as the run guide sets it (without it, see the next two tests)
    env = dict(
        os.environ,
        CEVA_DATA_DIR=str(store.parent),
        CEVA_TEXT_MODE="liev",
        PYTHONDONTWRITEBYTECODE="1",
    )
    before = listing(PACKAGE_DIR, store.parent, work)
    done = subprocess.run(  # noqa: S603  (our own interpreter and our own module)
        [sys.executable, "-m", "ceva_helper.topdesk.readonly_test", "--dry-run"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stdout[-500:] + done.stderr[-500:]
    assert done.stderr == ""
    assert "Text mode: export." in done.stdout  # a value left in the environment is not used
    assert listing(PACKAGE_DIR, store.parent, work) == before


def start_like_the_command_file(store, tmp_path, name, **settings):
    """Run the dry run the way ceva-topdesk-test.exe starts it, on a fresh copy of the package.

    The command file runs "from ceva_helper.topdesk.readonly_test import main". Here a new Python
    does the same, on a copy of the package without any __pycache__ yet. Returns the files the
    run added or changed, in the copy, the data folder and the folder it ran in.
    """
    copy = tmp_path / name
    skip = shutil.ignore_patterns("__pycache__", "suppliers.py")  # never copy a filled list
    shutil.copytree(PACKAGE_DIR, copy / "ceva_helper", ignore=skip)
    (copy / "ceva_helper" / "lists" / "suppliers.py").write_text("SUPPLIERS = {}\n", "utf-8")
    work = tmp_path / f"{name} work"
    work.mkdir()
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX", "PYTHONPATH")
    }
    env.update(CEVA_DATA_DIR=str(store.parent), PYTHONPATH=str(copy), **settings)
    start = (
        "import sys; from ceva_helper.topdesk.readonly_test import main; import ceva_helper; "
        "print('PACKAGE', ceva_helper.__file__); sys.exit(main(['--dry-run', '--no-id']))"
    )
    before = listing(copy, store.parent, work)
    done = subprocess.run(  # noqa: S603  (our own interpreter and our own package)
        [sys.executable, "-c", start],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stdout[-500:] + done.stderr[-500:]
    assert f"PACKAGE {copy / 'ceva_helper' / '__init__.py'}" in done.stdout  # the copy ran
    after = listing(copy, store.parent, work)
    return copy, [Path(path) for path, _size in sorted(set(after) - set(before))]


def test_started_like_the_command_file_it_saves_compiled_code_only(store, tmp_path):
    copy, added = start_like_the_command_file(store, tmp_path, "plain")
    assert added  # Python saves its compiled copies of the package code the first time
    for path in added:  # and nothing else: no data, no log, nothing outside the package
        assert path.suffix == ".pyc" and path.parent.name == "__pycache__", path
        assert copy / "ceva_helper" in path.parents, path


def test_with_the_run_guide_setting_it_writes_no_file_at_all(store, tmp_path):
    _copy, added = start_like_the_command_file(
        store, tmp_path, "setting", PYTHONDONTWRITEBYTECODE="1"
    )
    assert added == []


# ---------------------------------------------------------------- problems end in plain words
def test_missing_address_is_a_set_up_problem(capsys):
    with pytest.raises(SystemExit) as stop:
        tool.main([])
    assert stop.value.code == 4
    with pytest.raises(SystemExit) as stop:
        tool.main(["--dry-run", "--base-url", "https://made-up.example/tas/api"])
    assert stop.value.code == 4


def test_plain_http_is_refused_before_any_login_question(store, capsys, monkeypatch):
    def no_question(*args, **kwargs):
        raise AssertionError("a login question was asked")

    monkeypatch.setattr(builtins, "input", no_question)
    monkeypatch.setattr(tool.getpass, "getpass", no_question)
    assert tool.main(["--base-url", "http://made-up.example/tas/api"]) == 4
    assert "https://" in capsys.readouterr().out


def test_the_token_is_asked_hidden_and_a_wrong_one_gives_exit_code_2(
    store, server, capsys, monkeypatch
):
    monkeypatch.setattr(tool, "plain_terminal", lambda: True)
    monkeypatch.setattr(builtins, "input", lambda prompt="": server.user)
    monkeypatch.setattr(tool.getpass, "getpass", lambda prompt="": "wrong-made-up-token")
    assert tool.main(["--base-url", server.base_url]) == 2
    out = capsys.readouterr().out
    assert "Login refused (401)" in out
    assert "wrong-made-up-token" not in out
    monkeypatch.setattr(tool.getpass, "getpass", lambda prompt="": server.token)
    assert (
        tool.main(["--base-url", server.base_url, "--from", "2030-01-01", "--to", "2030-01-31"])
        == 0
    )
    out = capsys.readouterr().out
    assert server.token not in out
    assert "Tickets read: 23 in 1 page(s)" in out


def test_missing_store_is_a_set_up_problem(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(tool, "SIM_DIR", tmp_path / "nothing here")
    monkeypatch.setenv("CEVA_RULES_FILE", str(tmp_path / "no rules file.json"))
    monkeypatch.setattr(pipeline, "TEXT_MODE", "export")
    monkeypatch.setenv("CEVA_TEXT_MODE", "export")
    assert tool.main(["--dry-run"]) == 4
    printed = capsys.readouterr().out
    assert "No rules found" in printed and "helper store not found" in printed


def test_ctrl_c_ends_cleanly(store, capsys, monkeypatch):
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(tool, "list_tickets", interrupt)
    assert tool.main(["--dry-run"]) == 130
    assert "Stopped with Ctrl+C" in capsys.readouterr().out


def test_an_unexpected_error_shows_its_type_only(store, capsys, monkeypatch):
    def crash(*args, **kwargs):
        raise RuntimeError("SECRET ticket text")

    monkeypatch.setattr(tool, "shape_check", crash)
    assert tool.main(["--dry-run"]) == 3
    out = capsys.readouterr().out
    assert "RuntimeError" in out
    assert "SECRET" not in out


def test_no_connection_gives_exit_code_3(store, capsys, monkeypatch):
    monkeypatch.setattr(tool, "plain_terminal", lambda: True)
    monkeypatch.setattr(builtins, "input", lambda prompt="": "made-up-reader")
    monkeypatch.setattr(tool.getpass, "getpass", lambda prompt="": "made-up-token")
    monkeypatch.setattr(tool, "TIMEOUT", 5)
    srv = fake.FakeTopdesk("export", LOOKUPS, count=1)  # never started, then closed: a dead port
    dead = srv.base_url
    srv.server_close()
    assert tool.main(["--base-url", dead]) == 3
    assert "No connection to TOPdesk" in capsys.readouterr().out


# ---------------------------------------------------------------- fixes after the code review
class OneAnswer:
    """A stand-in reader that gives the same answer to every read request."""

    local = True

    def __init__(self, status, data):
        """Keep the answer to give."""
        self.status, self.data, self.calls, self.sizes = status, data, 0, []

    def get(self, path, params=None):
        """Give the same answer again."""
        self.calls += 1
        self.sizes.append((params or {}).get("pageSize"))
        return self.status, self.data


def test_an_address_in_angle_brackets_is_not_html():
    text = (
        "01-01-2030 9:00 Made-up Sender:\n"
        "Van: Made Up <a.madeup@example.invalid>\n"
        "Aantal < 5 stuks\n"
        "  regel twee\n"
        "> quoted line\n"
    )
    clean, notes = tool.normalise(text)
    assert "html" not in notes
    assert "regel twee" in clean
    assert "Aantal < 5 stuks" in clean
    assert "<a.madeup@example.invalid>" in clean
    assert "HTML tags" not in tool.shape_of({"request": text})


def test_html_keeps_a_loose_angle_bracket_and_drops_comments():
    text = "<!DOCTYPE html><html><body><!-- made-up note --><p>Aantal &lt; 5</p><p>a < b</p></body>"
    clean, notes = tool.normalise(text)
    assert "html" in notes
    assert clean.splitlines() == ["Aantal < 5", "a < b"]


def test_stars_around_a_label_are_removed():
    text = FIRST_EMAIL.replace("Type verzoek:", "**Type verzoek:**").replace(
        "Locatie:", "**Locatie:**"
    )
    clean, notes = tool.normalise(text)
    assert "stars removed" in notes
    assert "**" not in clean
    assert proposals(text) == RIGHT
    assert "stars removed" not in tool.normalise(FIRST_EMAIL)[1]


def test_an_answer_that_is_not_a_list_stops_the_run():
    with pytest.raises(tool.StopError) as stop:
        tool.list_tickets(OneAnswer(200, {"message": "made up"}), *WINDOW, 5, 50)
    assert stop.value.code == 3
    assert "not a list" in stop.value.message
    tickets, _info = tool.list_tickets(OneAnswer(204, None), *WINDOW, 5, 50)
    assert tickets == []


def test_items_without_id_and_number_are_not_tickets():
    tickets, info = tool.list_tickets(OneAnswer(200, [{}, "text", {"request": "x"}]), *WINDOW, 5, 9)
    assert tickets == []
    assert info["not a ticket"] == 3


def test_a_repeating_server_is_stopped_by_the_page_cap_not_the_limit():
    reader = OneAnswer(206, [{"id": "same"}])
    tickets, info = tool.list_tickets(reader, *WINDOW, 1, 3)
    assert len(tickets) == 1
    assert info["stopped at the page cap"] == 1
    assert info["stopped at the limit"] == 0
    assert reader.calls <= 5


def test_no_id_asks_nine_fields_and_still_reads_every_ticket_once(server):
    reader = tool.Reader(server.base_url, server.user, server.token)
    nine = tool.FIELDS[1:]
    assert "id" not in nine and len(nine) == 9
    tickets, info = tool.list_tickets(reader, *WINDOW, 5, 500, fields=nine)
    asked = [p["fields"] for m, path, p in server.seen if path.endswith("/incidents")]
    assert all(fields == ",".join(tool.asked_names(nine)) for fields in asked)
    assert len(tickets) == 23 and info["read twice"] == 0
    assert all("id" not in t for t in tickets)


def test_no_id_in_a_whole_dry_run(store, capsys):
    assert tool.main(["--dry-run", "--no-id", "--shape-only"]) == 0
    out = capsys.readouterr().out
    assert "Fields asked from TOPdesk (9): number," in out
    assert "Tickets read: 120" in out


def test_a_mistyped_address_is_a_wrong_option():
    for bad in ("https://[x/tas/api", "https://made-up.example:abc/tas/api"):
        with pytest.raises(tool.StopError) as stop:
            tool.check_base_url(bad)
        assert stop.value.code == 4


def test_no_login_question_in_a_window_that_cannot_hide_the_token(store, capsys, monkeypatch):
    def no_question(*args, **kwargs):
        raise AssertionError("a login question was asked")

    monkeypatch.setattr(builtins, "input", no_question)
    monkeypatch.setattr(tool.getpass, "getpass", no_question)
    monkeypatch.setattr(tool, "plain_terminal", lambda: False)
    assert tool.main(["--base-url", "http://127.0.0.1:9/tas/api"]) == 4
    assert "cannot hide the token" in capsys.readouterr().out


def test_a_warning_that_typing_is_visible_stops_the_run(store, capsys, monkeypatch):
    def visible(prompt=""):
        tool.warnings.warn("Can not control echo on the terminal.", tool.getpass.GetPassWarning)
        raise AssertionError("the token was read although it could not be hidden")

    monkeypatch.setattr(tool, "plain_terminal", lambda: True)
    monkeypatch.setattr(builtins, "input", lambda prompt="": "made-up-reader")
    monkeypatch.setattr(tool.getpass, "getpass", visible)
    assert tool.main(["--base-url", "http://127.0.0.1:9/tas/api"]) == 4
    assert "cannot hide the token" in capsys.readouterr().out


def test_input_that_ends_or_is_empty_is_a_set_up_problem(store, capsys, monkeypatch):
    def ended(prompt=""):
        raise EOFError

    monkeypatch.setattr(tool, "plain_terminal", lambda: True)
    monkeypatch.setattr(builtins, "input", ended)
    assert tool.main(["--base-url", "http://127.0.0.1:9/tas/api"]) == 4
    assert "EOFError" not in capsys.readouterr().out
    monkeypatch.setattr(builtins, "input", lambda prompt="": "made-up-reader")
    monkeypatch.setattr(tool.getpass, "getpass", lambda prompt="": "   ")
    assert tool.main(["--base-url", "http://127.0.0.1:9/tas/api"]) == 4
    assert "must not be empty" in capsys.readouterr().out


def test_a_pasted_token_with_a_space_at_the_end_still_works(store, server, capsys, monkeypatch):
    monkeypatch.setattr(tool, "plain_terminal", lambda: True)
    monkeypatch.setattr(builtins, "input", lambda prompt="": server.user)
    monkeypatch.setattr(tool.getpass, "getpass", lambda prompt="": server.token + " ")
    args = ["--base-url", server.base_url, "--from", "2030-01-01", "--to", "2030-01-31"]
    assert tool.main([*args, "--shape-only"]) == 0
    assert server.token not in capsys.readouterr().out


def test_a_dry_run_with_one_date_stays_in_the_made_up_month(store, capsys):
    assert tool.main(["--dry-run", "--from", "2030-01-02", "--shape-only"]) == 0
    assert "from 2030-01-02 to 2030-01-31" in capsys.readouterr().out


def test_help_holds_the_set_up_and_the_rules(capsys):
    with pytest.raises(SystemExit) as stop:
        tool.main(["--help"])
    assert stop.value.code == 0
    out = capsys.readouterr().out
    for words in (
        "CEVA_DATA_DIR",
        "Tee-Object",
        "notebook",
        "OLLAMA_DEBUG",
        "--shape-only --labels",
    ):
        assert words in out


def test_calls_to_ollama_never_go_through_a_proxy(monkeypatch):
    import socket
    import urllib.error
    import urllib.request

    def reached(listener):
        """True when something connected to the made-up proxy."""
        try:
            conn, _addr = listener.accept()
        except TimeoutError:
            return False
        conn.close()
        return True

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(5)
    listener.settimeout(1)
    proxy = f"http://127.0.0.1:{listener.getsockname()[1]}"
    for name in ("HTTP_PROXY", "http_proxy"):
        monkeypatch.setenv(name, proxy)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(urllib.request, "_opener", None)  # pytest puts the old value back
    target = "http://127.0.0.1:9/api/embed"  # nothing listens there
    try:
        # without the fix the made-up text would travel to the proxy
        with pytest.raises((urllib.error.URLError, OSError)):
            urllib.request.urlopen(target, data=b"made-up text", timeout=2)  # noqa: S310
        assert reached(listener)
        tool.no_proxy_for_ollama()
        with pytest.raises((urllib.error.URLError, OSError)):
            urllib.request.urlopen(target, data=b"made-up text", timeout=2)  # noqa: S310
        assert not reached(listener)
    finally:
        listener.close()


def test_linked_fields_are_asked_as_name_and_come_back_with_their_saved_value(server):
    """Real TOPdesk leaves out a linked field asked as plain 'category'; it needs 'category.name'."""
    assert fake.LINKED == tool.LINKED
    asked = tool.asked_names(tool.FIELDS[1:])
    assert "category.name" in asked and "number" in asked and "category" not in asked
    reader = tool.Reader(server.base_url, server.user, server.token)
    tickets, _info = tool.list_tickets(reader, *WINDOW, 10, 500, fields=tool.FIELDS[1:])
    shapes = [tool.saved_shape(t, "category") for t in tickets]
    assert "filled" in shapes and "missing" not in shapes
    # asked the old way, the fake server (like TOPdesk) sends no Category at all
    status, data = reader.get("/incidents", {"fields": "number,category", "pageSize": 3})
    assert status in (200, 206) and all("category" not in item for item in data)
