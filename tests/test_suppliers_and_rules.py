"""CEVA's supplier list and the rules file (run without the data folder). Made-up data only."""

import json
import sqlite3

import pandas as pd
import pytest

from ceva_helper.commands import export_rules
from ceva_helper.core import pipeline
from ceva_helper.lists import supplier_names
from ceva_helper.topdesk import readonly_test as tool

LOOKUPS = {
    "category": {"hermeting": "Cat Meten", "voorraadcontrole": "Cat Voorraad"},
    "subcategory": {"hermeting": "Sub Afmeting"},
    "site": {"BFC1": "BFC1", "BFC2": "BFC2"},
}


@pytest.fixture
def supplier_xlsx(tmp_path):
    """A made-up supplier list with the same two columns as CEVA's file."""
    path = tmp_path / "Suppliers V2.xlsx"
    pd.DataFrame(
        {
            "Supplier number": ["100042-r", "200300", 300400, "300400-r", "", "400500"],
            "Supplier name": [
                "100042-r Made-up Partner BV",
                "Made-up Supplier NV",
                "Made-up A",
                "Made-up B",
                "Made-up empty number",
                "",
            ],
        }
    ).to_excel(path, index=False)
    return path


def test_supplier_names_exact_and_digits(supplier_xlsx):
    names, note = supplier_names.load_supplier_names(supplier_xlsx)
    assert names is not None and "4 suppliers" in note
    assert names.name_for("100042-r") == "100042-r Made-up Partner BV"
    assert names.name_for("100042") == "100042-r Made-up Partner BV"  # digits only
    assert names.name_for("200300") == "Made-up Supplier NV"
    assert names.name_for("200300-r") == "Made-up Supplier NV"
    assert names.name_for("300400") == "Made-up A"  # exact wins (Excel number, no '.0')
    assert names.name_for("999999") is None
    assert names.name_for("") is None
    frame = names.as_frame()
    assert {"100042", "100042-r", "200300-r"} <= set(frame["supplier_id"])
    assert "300400-r" in set(frame["supplier_id"])  # exact row kept; digits ambiguous
    assert names.by_digits.get("300400") is None  # two names for the same digits: no guess


def test_supplier_names_missing_file_and_bad_columns(tmp_path):
    names, note = supplier_names.load_supplier_names(tmp_path / "nothing.xlsx")
    assert names is None and "not found" in note
    bad = tmp_path / "bad.xlsx"
    pd.DataFrame({"A": [1], "B": [2]}).to_excel(bad, index=False)
    names, note = supplier_names.load_supplier_names(bad)
    assert names is None and "columns" in note


def test_compare_uses_the_topdesk_name(supplier_xlsx):
    names, _ = supplier_names.load_supplier_names(supplier_xlsx)
    result = {"proposals": {"Supplier": ("100042-r", "rule", "Seller ID: 100042")}, "choices": {}}
    inc = {"supplier": {"id": "x", "name": "100042-r  Made-up Partner BV"}}
    row = tool.compare(result, inc, names)
    assert row["out"]["Supplier"] == "right"
    assert row["supplier in list"] is True
    assert tool.compare(result, inc)["out"]["Supplier"] == "wrong"  # without the list
    other = {"proposals": {"Supplier": ("777777-r", "rule", "x")}, "choices": {}}
    assert tool.compare(other, inc, names)["supplier in list"] is False


def make_store(folder):
    """A made-up helper store like the real one."""
    sim = folder / "10 Simulated TOPdesk (Plan B)"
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
    return sim


def test_export_rules_then_run_without_data_folder(tmp_path, monkeypatch, capsys):
    sim = make_store(tmp_path / "data")
    out = tmp_path / "rules" / "learned_rules.json"
    assert export_rules.main(["--store", str(sim / "helper_store.sqlite"), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["category"] == LOOKUPS["category"]
    assert data["site"] == LOOKUPS["site"]
    assert set(data["settings"]) == {"zero_code", "train_end", "test_start"}
    text = out.read_text(encoding="utf-8")
    assert "share" not in text and "count" not in text  # labels only, no counts
    raw = out.read_bytes()
    assert raw.endswith(b"}\n") and b"\r" not in raw  # one newline at the end, no Windows line ends
    # no data folder at all: the tool reads the rules file instead
    empty = tmp_path / "no data" / "10 Simulated TOPdesk (Plan B)"
    monkeypatch.setattr(tool, "SIM_DIR", empty)
    monkeypatch.setenv("CEVA_RULES_FILE", str(out))
    lookups, zero, settings = tool.load_store()
    assert lookups == LOOKUPS and zero == "ITEM000000249"
    assert "rules file" in capsys.readouterr().out
    # and a whole dry run works without the data folder
    monkeypatch.setattr(pipeline, "TEXT_MODE", "export")
    monkeypatch.setenv("CEVA_TEXT_MODE", "export")
    monkeypatch.setenv("CEVA_SUPPLIER_FILE", str(tmp_path / "no supplier list.xlsx"))
    assert (
        tool.main(["--dry-run", "--dry-run-shape", "live", "--text-mode", "live", "--no-id"]) == 0
    )
    printed = capsys.readouterr().out
    assert "Errors: 0" in printed and "supplier list was not found" in printed


def test_no_rules_at_all_gives_a_clear_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "SIM_DIR", tmp_path / "nothing")
    monkeypatch.setenv("CEVA_RULES_FILE", str(tmp_path / "missing.json"))
    with pytest.raises(tool.StopError) as stop:
        tool.load_store()
    assert stop.value.code == 4 and "No rules found" in stop.value.message


def test_export_rules_leaves_out_long_numbers(tmp_path):
    sim = make_store(tmp_path / "data")
    db = sqlite3.connect(sim / "helper_store.sqlite")
    db.execute("INSERT INTO lookup_site VALUES ('123456', 'BFC2', 1.0, 5)")
    db.commit()
    db.close()
    out = tmp_path / "rules.json"
    assert export_rules.main(["--store", str(sim / "helper_store.sqlite"), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "123456" not in data["site"] and data["site"] == LOOKUPS["site"]
