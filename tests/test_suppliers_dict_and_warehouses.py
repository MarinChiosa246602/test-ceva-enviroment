"""The supplier list as a Python dictionary, and CEVA's warehouse list. Made-up data only.

Every supplier number and name here is invented. The warehouse rows are the table CEVA sent
(compound name, city, site name); they hold no ticket data.
"""

import importlib.util
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from ceva_helper.commands import check_setup, import_suppliers
from ceva_helper.core import pipeline
from ceva_helper.lists import supplier_names, suppliers, warehouses
from ceva_helper.topdesk import readonly_test as tool

ROOT = Path(__file__).resolve().parent.parent  # the code folder (the one with pyproject.toml)

# made-up suppliers: a quote, an apostrophe and a backslash in the names on purpose
MADE_UP = {
    "Supplier number": ["300400", "100042-r", "99", 500600, "100042-R", "", "700800"],
    "Supplier name": [
        "Made-up A",
        'Made-up "Quote" Partner BV',
        "Made-up O'Neill \\ Backslash NV",
        "Made-up Excel number",
        "Made-up second name for the same number",
        "Made-up empty number",
        "",
    ],
}
# what the dictionary must hold: sorted by number, empty rows left out; '100042-r' and
# '100042-R' stay apart (in the file's order), so the helper sees both names, as in the file
EXPECTED = {
    "99": "Made-up O'Neill \\ Backslash NV",
    "100042-r": 'Made-up "Quote" Partner BV',
    "100042-R": "Made-up second name for the same number",
    "300400": "Made-up A",
    "500600": "Made-up Excel number",
}
DONE = (
    "Done: 5 suppliers written to suppliers.py.\n"
    "Note: 1 supplier number(s) come twice with different names. Check them in your list: "
    "the helper uses the first of the names.\n"
    "Start the helper again, so it reads the new list.\n"
)


@pytest.fixture
def no_env(monkeypatch):
    """No CEVA_SUPPLIER_FILE from the laptop leaks into these tests."""
    monkeypatch.delenv("CEVA_SUPPLIER_FILE", raising=False)


@pytest.fixture
def made_up_xlsx(tmp_path):
    """A made-up supplier list with the same two columns as CEVA's file."""
    path = tmp_path / "made-up suppliers.xlsx"
    pd.DataFrame(MADE_UP).to_excel(path, index=False)
    return path


def load_module(path):
    """Import a written suppliers.py from its path, without touching lists/suppliers.py."""
    spec = importlib.util.spec_from_file_location("made_up_suppliers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def all_names():
    """Every made-up supplier name, to check that none is ever printed."""
    return [name for name in MADE_UP["Supplier name"] if name]


# ================================================================ the converter
def test_converter_on_an_xlsx_writes_a_dictionary_that_imports(made_up_xlsx, tmp_path, capsys):
    out = tmp_path / "out" / "suppliers.py"
    assert import_suppliers.main([str(made_up_xlsx), "--out", str(out)]) == 0
    printed = capsys.readouterr()
    assert printed.out == DONE
    for name in all_names():
        assert name not in printed.out and name not in printed.err
    module = load_module(out)
    assert module.SUPPLIERS == EXPECTED
    assert list(module.SUPPLIERS) == ["99", "100042-r", "100042-R", "300400", "500600"]
    assert module.__doc__ == import_suppliers.DOCSTRING
    first = out.read_text(encoding="utf-8").splitlines()[0]
    assert date.today().isoformat() in first and "5 suppliers" in first
    assert not out.with_name("suppliers.py.tmp").exists()


def test_converter_on_a_csv_keeps_quotes_and_other_letters(tmp_path, capsys):
    path = tmp_path / "made-up suppliers.csv"
    pd.DataFrame(
        {
            "Supplier ID": ["200300", "100001-r"],
            "Supplier Name": ['Made-up Caf\u00e9 "Les \\ Deux" BV', "Made-up Partner's Shop"],
        }
    ).to_csv(path, index=False, encoding="utf-8-sig")
    out = tmp_path / "suppliers.py"
    assert import_suppliers.main([str(path), "--out", str(out)]) == 0
    assert capsys.readouterr().out.startswith("Done: 2 suppliers written to suppliers.py.\n")
    assert load_module(out).SUPPLIERS == {
        "100001-r": "Made-up Partner's Shop",
        "200300": 'Made-up Caf\u00e9 "Les \\ Deux" BV',
    }


def test_the_dictionary_and_the_file_give_the_same_names(
    made_up_xlsx, tmp_path, monkeypatch, no_env
):
    out = tmp_path / "suppliers.py"
    assert import_suppliers.main([str(made_up_xlsx), "--out", str(out)]) == 0
    from_file, _ = supplier_names.load_supplier_names(made_up_xlsx)
    monkeypatch.setattr(suppliers, "SUPPLIERS", load_module(out).SUPPLIERS)
    from_dict, note = supplier_names.load_supplier_names()
    assert "from src/ceva_helper/lists/suppliers.py" in note
    for number in [*map(str, MADE_UP["Supplier number"]), "100042", "300400-r", "555"]:
        assert from_dict.name_for(number) == from_file.name_for(number), number
    assert from_dict.name_for("100042") is None  # two names for these digits: not guessed


def test_a_csv_from_dutch_excel_is_read(tmp_path):
    path = tmp_path / "made-up suppliers.csv"
    text = "Supplier number;Supplier name\r\n200300;Made-up Caf\u00e9, Amsterdam\r\n"
    path.write_bytes(text.encode("cp1252"))  # semicolons and Windows letters, as Excel saves it
    out = tmp_path / "suppliers.py"
    assert import_suppliers.main([str(path), "--out", str(out)]) == 0
    assert load_module(out).SUPPLIERS == {"200300": "Made-up Caf\u00e9, Amsterdam"}


def test_an_empty_file_name_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(suppliers, "SUPPLIERS", {"111111": "Made-up from the dictionary"})
    out = tmp_path / "suppliers.py"
    assert import_suppliers.main(["", "--out", str(out)]) == 1
    assert "no supplier list file was named" in capsys.readouterr().err
    assert not out.exists()


def test_an_installed_copy_in_site_packages_is_refused(made_up_xlsx, tmp_path, monkeypatch, capsys):
    installed = tmp_path / "Lib" / "site-packages" / "ceva_helper" / "lists" / "suppliers.py"
    monkeypatch.setattr(import_suppliers, "OUT", installed)
    assert import_suppliers.main([str(made_up_xlsx)]) == 1
    assert "installed copy (in site-packages)" in capsys.readouterr().err
    assert not installed.parent.exists()
    out = tmp_path / "suppliers.py"  # a file named with --out is written as asked
    assert import_suppliers.main([str(made_up_xlsx), "--out", str(out)]) == 0
    assert import_suppliers.reads_back(out.read_text(encoding="utf-8")) == EXPECTED


def test_a_failed_write_keeps_the_old_file_and_leaves_no_copy(
    made_up_xlsx, tmp_path, monkeypatch, capsys
):
    out = tmp_path / "suppliers.py"
    out.write_text("OLD", encoding="utf-8")

    def refuse(self, target):
        raise PermissionError("made-up: the file is in use")

    monkeypatch.setattr(Path, "replace", refuse)
    assert import_suppliers.main([str(made_up_xlsx), "--out", str(out)]) == 1
    err = capsys.readouterr().err
    assert "could not be written (PermissionError). Nothing was written." in err
    assert out.read_text(encoding="utf-8") == "OLD"
    assert not out.with_name("suppliers.py.tmp").exists()


def test_the_written_file_passes_the_code_checks(made_up_xlsx, tmp_path):
    if importlib.util.find_spec("ruff") is None:
        pytest.skip("ruff is not installed (uv sync installs it)")
    out = tmp_path / "suppliers.py"
    assert import_suppliers.main([str(made_up_xlsx), "--out", str(out)]) == 0
    config = str(ROOT / "pyproject.toml")
    for args in (["format", "--check"], ["check"]):
        done = subprocess.run(  # noqa: S603  (our own interpreter, ruff, a made-up file)
            [sys.executable, "-m", "ruff", *args, "--no-cache", "--config", config, str(out)],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("problem", ["missing", "columns", "no suppliers"])
def test_converter_refuses_with_a_clear_message(problem, tmp_path, capsys):
    path = tmp_path / "list.xlsx"
    if problem == "columns":
        pd.DataFrame({"A": ["1"], "B": ["2"]}).to_excel(path, index=False)
    elif problem == "no suppliers":
        pd.DataFrame({"Supplier number": ["", "100"], "Supplier name": ["Made-up", ""]}).to_excel(
            path, index=False
        )
    out = tmp_path / "suppliers.py"
    out.write_text("OLD", encoding="utf-8")  # a refusal never touches the file that is there
    assert import_suppliers.main([str(path), "--out", str(out)]) == 1
    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err.startswith("Stopped: ") and "Nothing was written." in printed.err
    words = {"missing": "not found", "columns": "columns", "no suppliers": "0 suppliers"}
    assert words[problem] in printed.err
    assert "Traceback" not in printed.err
    assert out.read_text(encoding="utf-8") == "OLD"


def test_converter_from_the_command_line_shows_no_traceback(tmp_path):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("CEVA_SUPPLIER_FILE", None)
    out = tmp_path / "suppliers.py"
    done = subprocess.run(  # noqa: S603  (our own interpreter and our own script)
        [
            sys.executable,
            "-m",
            "ceva_helper.commands.import_suppliers",
            str(tmp_path / "no list.xlsx"),
            "--out",
            str(out),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 1
    assert "Stopped: " in done.stderr and "Traceback" not in done.stderr
    assert not out.exists()


def test_the_package_dictionary_has_the_same_docstring_and_only_texts():
    assert suppliers.__doc__ == import_suppliers.DOCSTRING
    assert isinstance(suppliers.SUPPLIERS, dict)  # empty in the package, filled by the owner
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in suppliers.SUPPLIERS.items())
    assert import_suppliers.reads_back(import_suppliers.render({})) == {}


# ================================================================ where the list comes from
def test_order_a_a_named_file_wins_over_the_dictionary(made_up_xlsx, monkeypatch, no_env):
    monkeypatch.setattr(suppliers, "SUPPLIERS", {"111111": "Made-up from the dictionary"})
    names, note = supplier_names.load_supplier_names(made_up_xlsx)
    assert names.name_for("300400") == "Made-up A"
    assert names.name_for("111111") is None
    assert "from made-up suppliers.xlsx: 4 suppliers" in note
    # the same with the environment variable
    monkeypatch.setenv("CEVA_SUPPLIER_FILE", str(made_up_xlsx))
    names, note = supplier_names.load_supplier_names()
    assert names.name_for("300400") == "Made-up A" and "made-up suppliers.xlsx" in note


def test_order_a_a_named_file_that_is_missing_does_not_fall_back(tmp_path, monkeypatch, no_env):
    monkeypatch.setattr(suppliers, "SUPPLIERS", {"111111": "Made-up from the dictionary"})
    monkeypatch.setenv("CEVA_SUPPLIER_FILE", str(tmp_path / "no list.xlsx"))
    names, note = supplier_names.load_supplier_names()
    assert names is None and "was not found (no list.xlsx)" in note


def test_order_b_the_dictionary_when_it_is_filled(made_up_xlsx, monkeypatch, no_env):
    monkeypatch.setattr(supplier_names, "DEFAULT_FILE", made_up_xlsx)  # (c) is there too
    monkeypatch.setattr(
        suppliers, "SUPPLIERS", {"100042-r": "100042-r Made-up Partner BV", "200300": "Made-up NV"}
    )
    names, note = supplier_names.load_supplier_names()
    assert note == "CEVA's supplier list from src/ceva_helper/lists/suppliers.py: 2 suppliers"
    assert names.name_for("100042-r") == "100042-r Made-up Partner BV"
    assert names.name_for("100042") == "100042-r Made-up Partner BV"  # digits only, as before
    assert names.name_for("200300-r") == "Made-up NV"
    assert names.name_for("300400") is None  # the xlsx is not read
    assert set(names.as_frame()["supplier_id"]) >= {"100042", "100042-r", "200300"}


def test_order_c_the_data_folder_file_when_the_dictionary_is_empty(
    made_up_xlsx, monkeypatch, no_env
):
    monkeypatch.setattr(suppliers, "SUPPLIERS", {})
    monkeypatch.setattr(supplier_names, "DEFAULT_FILE", made_up_xlsx)
    names, note = supplier_names.load_supplier_names()
    assert names.name_for("99") == "Made-up O'Neill \\ Backslash NV"
    assert note == "CEVA's supplier list read (read-only) from made-up suppliers.xlsx: 4 suppliers"


def test_order_d_nothing_at_all(tmp_path, monkeypatch, no_env):
    monkeypatch.setattr(suppliers, "SUPPLIERS", {})
    monkeypatch.setattr(supplier_names, "DEFAULT_FILE", tmp_path / "Suppliers V2.xlsx")
    names, note = supplier_names.load_supplier_names()
    assert names is None
    assert "was not found" in note and "src/ceva_helper/lists/suppliers.py is empty" in note
    assert note.endswith("Supplier stays a number")


def test_a_broken_dictionary_file_does_not_stop_the_helper(made_up_xlsx, monkeypatch, no_env):
    # importing lists/suppliers.py now fails
    monkeypatch.setitem(sys.modules, "ceva_helper.lists.suppliers", None)
    monkeypatch.setattr(supplier_names, "DEFAULT_FILE", made_up_xlsx)
    names, note = supplier_names.load_supplier_names()
    assert names is not None and "made-up suppliers.xlsx" in note  # (c) still works
    assert "src/ceva_helper/lists/suppliers.py could not be read (" in note  # not hidden
    monkeypatch.setattr(supplier_names, "DEFAULT_FILE", made_up_xlsx.with_name("none.xlsx"))
    names, note = supplier_names.load_supplier_names()
    assert names is None and "src/ceva_helper/lists/suppliers.py could not be read (" in note


def test_the_set_up_line_of_the_dictionary_does_not_depend_on_the_day(monkeypatch):
    monkeypatch.setattr(suppliers, "SUPPLIERS", {})
    assert check_setup.supplier_dict_line() == "empty"
    monkeypatch.setattr(suppliers, "SUPPLIERS", {"2": "Made-up B", "1": "Made-up A"})
    line = check_setup.supplier_dict_line()
    assert line.startswith("2 suppliers, list code ")
    monkeypatch.setattr(suppliers, "SUPPLIERS", {"1": "Made-up A", "2": "Made-up B"})
    assert check_setup.supplier_dict_line() == line  # the same list: the same line


def test_the_set_up_fingerprint_ignores_the_supplier_list_and_line_ends(tmp_path, monkeypatch):
    package = tmp_path / "ceva_helper"  # a made-up package with one code file and the list
    (package / "lists").mkdir(parents=True)
    (package / "engine.py").write_text("X = 1\n", encoding="utf-8")
    (package / "lists" / "suppliers.py").write_text("SUPPLIERS = {}\n", encoding="utf-8")
    monkeypatch.setattr(check_setup, "PACKAGE_DIR", package)
    first, count = check_setup.code_hash()
    assert count == 1
    (package / "lists" / "suppliers.py").write_text("SUPPLIERS = {'1': 'x'}\n", encoding="utf-8")
    assert check_setup.code_hash()[0] == first  # a new supplier list: the same code
    (package / "engine.py").write_text("X = 2\n", encoding="utf-8")
    assert check_setup.code_hash()[0] != first  # changed code: another hash
    # the short codes of uv.lock and the rules file do not depend on the line ends either
    (tmp_path / "unix.txt").write_bytes(b"made-up = 1\nlock = 2\n")
    (tmp_path / "windows.txt").write_bytes(b"made-up = 1\r\nlock = 2\r\n")
    assert check_setup.short_hash(tmp_path / "unix.txt") == check_setup.short_hash(
        tmp_path / "windows.txt"
    )
    assert check_setup.short_hash(tmp_path / "gone.txt") == "missing"


# ================================================================ CEVA's warehouse list
# The table as handed over. The tests of single spellings use this copy, so a row that CEVA
# adds to lists/warehouses.py never breaks them; the tests of the rules run on the live table.
AS_HANDED_OVER = {
    "BFC": ("Waalwijk", "BFC"),
    "BFC 2": ("Waalwijk", "BFC"),
    "BFC XL": ("Nieuwegein", "BFC XL"),
    "BFC XL2": ("Oosterhout", "BFC XL2"),
    "BRC": ("Waalwijk", "BRC"),
    "TEST group": ("Teststad", "TEST Warehouse Alpha"),
    "Veerweg": ("Waalwijk", "Veerweg"),
}


@pytest.fixture
def handed_over(monkeypatch):
    """The pipeline uses the table as handed over (put back after the test)."""
    monkeypatch.setattr(pipeline, "WAREHOUSE_SPELLINGS", warehouses.spellings(AS_HANDED_OVER))


@pytest.mark.parametrize(
    "value", ["BFC XL", "bfc-xl", " BFC 2 ", None, "", "TEST Warehouse Alpha", "Hal_7 / b\u00e9"]
)
def test_the_warehouse_spelling_rule_is_the_pipeline_rule(value):
    assert warehouses.spelling_key(value) == pipeline.norm_location(value)


def test_every_compound_name_finds_itself():
    spell = warehouses.spellings()
    for compound in warehouses.WAREHOUSES:
        assert spell[warehouses.spelling_key(compound)] == compound
    assert spell == pipeline.WAREHOUSE_SPELLINGS


@pytest.mark.parametrize(
    ("written", "compound"),
    [
        ("BFC", "BFC"),  # also the site name of BFC 2: the compound name wins
        ("BFC 2", "BFC 2"),
        ("bfc2", "BFC 2"),
        ("BFC-XL", "BFC XL"),
        ("bfc xl2", "BFC XL2"),
        ("BRC", "BRC"),
        ("veerweg", "Veerweg"),
        ("Nieuwegein", "BFC XL"),  # a city with one warehouse
        ("OOSTERHOUT", "BFC XL2"),
        ("Teststad", "TEST group"),
        ("TEST Warehouse Alpha", "TEST group"),  # the site name of the test environment
        ("test-warehouse alpha", "TEST group"),
        ("TEST group", "TEST group"),
    ],
)
def test_warehouse_spellings(written, compound, handed_over):
    assert pipeline.WAREHOUSE_SPELLINGS[pipeline.norm_location(written)] == compound


def test_a_city_with_several_warehouses_finds_nothing(handed_over):
    assert "WAALWIJK" not in pipeline.WAREHOUSE_SPELLINGS
    assert "XL" not in pipeline.WAREHOUSE_SPELLINGS  # left to the learned spellings


def test_the_tie_rule_on_a_made_up_table():
    table = {
        "Hal A": ("Made-up Town", "Hal Noord"),
        "Hal B": ("Made-up Town", "Hal A"),  # its site name is the compound name of row 1
        "Hal C": ("Made-up Village", "Hal Noord 2"),
        "Hal-D": ("Other Town", "Shared"),
        "Hal E": ("Fourth Town", "Shared"),  # a site name of two rows
    }
    spell = warehouses.spellings(table)
    assert spell["HALA"] == "Hal A"  # the compound name wins over row 2's site name
    assert spell["HALNOORD"] == "Hal A"  # a site name of one row
    assert spell["MADEUPVILLAGE"] == "Hal C"  # a city of one row
    assert spell["HALD"] == "Hal-D"
    assert "MADEUPTOWN" not in spell  # a city of two rows
    assert "SHARED" not in spell  # a site name of two rows


def test_a_badly_written_row_gives_a_clear_message():
    with pytest.raises(ValueError, match="the row of 'Hal A' must be"):
        warehouses.spellings({"Hal A": "Made-up Town"})
    # two compound names with one spelling: one row would never be found, so it stops
    with pytest.raises(ValueError, match="'X-1' and 'X 1' are the same spelling"):
        warehouses.spellings({"X 1": ("Town X", "Site X"), "X-1": ("Town Y", "Site Y")})


def test_the_check_command_prints_the_operator_group(capsys):
    compound = next(iter(warehouses.WAREHOUSES))  # any row of the live table finds itself
    assert warehouses.main([compound.lower(), "Made-up hal 9"]) == 0
    out = capsys.readouterr().out
    assert f'"{compound.lower()}" -> Operator Group {compound} (CEVA warehouse list)' in out
    assert 'Locatie "Made-up hal 9" -> not in the warehouse list' in out
    assert warehouses.main([]) == 4


def test_the_check_command_looks_up_a_text_that_starts_with_a_dash(capsys):
    assert warehouses.main(["-Made-up", "Made-up -h"]) == 0  # texts, not options
    out = capsys.readouterr().out
    assert 'Locatie "-Made-up" -> not in the warehouse list' in out
    assert 'Locatie "Made-up -h" -> not in the warehouse list' in out
    with pytest.raises(SystemExit) as stop:  # only a first -h or --help asks for the help
        warehouses.main(["--help"])
    assert stop.value.code == 0
    assert capsys.readouterr().out.startswith("usage: ceva-warehouse")


# ================================================================ propose_fields uses the list first
LOOKUPS = {
    "category": {},
    "subcategory": {},
    # made-up learned spellings: one that CEVA's list also has, two that it has not
    "site": {"NIEUWEGEIN": "Made-up learned queue", "XL": "BFC XL", "WAALWIJK": "Made-up W"},
}


def operator_group(location):
    """The Operator Group proposal for a made-up email with this Locatie line."""
    body = f"Type verzoek: Hermeting\nLocatie: {location}\nSeller ID: 100042"
    form = pipeline.read_form(body)
    kind = {"kind": "bol template (LVB)", "template": None, "stream": "LVB"}
    return pipeline.propose_fields(form, kind, LOOKUPS).get("Operator Group")


def test_propose_fields_looks_at_the_warehouse_list_first(handed_over):
    assert operator_group("Nieuwegein") == (
        "BFC XL",
        "rule: Locatie -> CEVA warehouse list",
        "Locatie: Nieuwegein",
    )
    assert operator_group("TEST Warehouse Alpha")[0] == "TEST group"


def test_propose_fields_falls_back_to_the_learned_spellings(handed_over):
    assert operator_group("XL") == ("BFC XL", "rule: Locatie -> site queue", "Locatie: XL")
    assert operator_group("Waalwijk") == (
        "Made-up W",
        "rule: Locatie -> site queue",
        "Locatie: Waalwijk",
    )
    assert operator_group("Made-up hal 9") is None
    assert operator_group("") is None


def test_the_whole_run_and_the_read_only_counts_use_the_warehouse_list(handed_over):
    email = (
        "01-01-2030 9:00 PERSON_1:\nOnderwerp: Made-up request\nType verzoek: Hermeting\n"
        "Locatie: Oosterhout\nSeller ID: 100042\nGraag meten ITEM000000111\n"
    )
    ticket = {"Call Number": "M0000 0001", "request": email, "created": pd.Timestamp("2030-01-01")}
    result = pipeline.run(ticket, LOOKUPS, {}, None)
    assert result["proposals"]["Operator Group"][:2] == (
        "BFC XL2",
        "rule: Locatie -> CEVA warehouse list",
    )
    inc = {"number": "M0000 0001", "request": email, "creationDate": "2030-01-01T08:00:00Z"}
    res = tool.run_helper([inc], LOOKUPS, None, {})
    assert res["why"]["site in CEVA's warehouse list"] == 1
    assert res["why"]["site known to our Operator Group rule"] == 1
