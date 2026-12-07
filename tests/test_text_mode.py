"""Tests for the text-mode switch of the helper (core/pipeline.py, CEVA_TEXT_MODE).

Only MADE-UP text is used here: made-up emails, made-up product numbers and made-up sender names.
No CEVA data is read. The existing tests in test_helper.py prove that export mode is unchanged.
"""

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from ceva_helper.core import pipeline

ROOT = Path(__file__).resolve().parent.parent  # the code folder (the one with pyproject.toml)

LOOKUPS = {
    "category": {"hermeting": "Cat Meten"},
    "subcategory": {"hermeting": "Sub Afmeting"},
    "site": {"BFC2": "BFC2"},
}
# A made-up live email: a real-looking sender, two 13-digit numbers, one bol SKU, zeros.
LIVE_EMAIL = (
    "10-10-2030 09:15 Made-up Sender:\n"
    "Onderwerp: Made-up request\n"
    "Type verzoek: Hermeting\n"
    "Locatie: BFC2\n"
    "Seller ID: 100042\n"
    "Graag opnieuw meten: 8710000000017 en 8710000000024, bol SKU 2950000000011,\n"
    "nog een keer 8710000000017, leeg 0000000000000 en ITEM000000111.\n"
    "Met vriendelijke groet,\n"
    "Made-up Sender"
)


@pytest.fixture
def live(monkeypatch):
    """Switch the helper to live text for one test; pytest puts 'export' back afterwards."""
    monkeypatch.setattr(pipeline, "TEXT_MODE", "live")


def kind_of(email):
    parts = pipeline.clean_email(email)
    return pipeline.classify(parts, pipeline.read_form(parts["body"]))["kind"]


def run_python(code_or_module, tmp_path, mode, as_module=False):
    """Start a new Python with CEVA_TEXT_MODE set, in the code folder, on an EMPTY data folder."""
    env = dict(os.environ, CEVA_DATA_DIR=str(tmp_path), PYTHONDONTWRITEBYTECODE="1")
    if mode is None:
        env.pop("CEVA_TEXT_MODE", None)
    else:
        env["CEVA_TEXT_MODE"] = mode
    args = ["-m", code_or_module] if as_module else ["-c", code_or_module]
    return subprocess.run(  # noqa: S603  (our own interpreter and our own modules)
        [sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300
    )


# ---------------------------------------------------------------- the default: export
def test_default_mode_is_export():
    assert pipeline.TEXT_MODE == "export"
    assert pipeline.TEXT_MODES == ("export", "live")


def test_export_mode_reads_item_tokens_only():
    assert pipeline.product_codes(LIVE_EMAIL) == ["ITEM000000111"]
    assert pipeline.product_codes("ITEM000000002 ITEM000000001 ITEM000000002") == [
        "ITEM000000002",
        "ITEM000000001",
    ]
    assert pipeline.product_codes("ITEM000000009 ITEM000000001", "ITEM000000009") == [
        "ITEM000000001"
    ]


def test_export_mode_calls_a_named_sender_a_mailbox():
    assert kind_of(LIVE_EMAIL) == "Warehouse or system mailbox"
    assert kind_of(LIVE_EMAIL.replace("Made-up Sender", "PERSON_7")) == "bol template (LVB)"


def test_registry_has_an_empty_mailbox_list():
    assert pipeline.REGISTRY["mailboxes"] == []


# ---------------------------------------------------------------- live mode
def test_live_mode_finds_eans_in_order_once(live):
    assert pipeline.product_codes(LIVE_EMAIL) == [
        "8710000000017",
        "8710000000024",
        "ITEM000000111",
    ]


def test_live_mode_ignores_bsku_zeros_and_the_zero_code(live):
    codes = pipeline.product_codes(LIVE_EMAIL, zero_code="ITEM000000111")
    assert codes == ["8710000000017", "8710000000024"]
    assert pipeline.product_codes("2950000000011 0000000000000") == []
    # 12 and 14 digits are not product numbers for the helper
    assert pipeline.product_codes("871000000001 87100000000171") == []


def test_live_mode_real_sender_with_type_line_is_a_bol_template(live):
    assert kind_of(LIVE_EMAIL) == "bol template (LVB)"


def test_live_mode_real_sender_without_type_line_is_free_text(live):
    email = "10-10-2030 09:15 Made-up Sender:\nOnderwerp: Vraag\nWaar is mijn voorraad?\n"
    assert kind_of(email) == "Free text request"


def test_live_mode_known_mailbox_stays_a_mailbox(live, monkeypatch):
    monkeypatch.setitem(pipeline.REGISTRY, "mailboxes", ["Made-up Warehouse Desk"])
    email = (
        "10-10-2030 09:15 made-up warehouse desk BFC2:\nOnderwerp: Melding\nPallet staat klaar.\n"
    )
    assert kind_of(email) == "Warehouse or system mailbox"
    # the Type line wins: a bol form is a bol form, whoever sent it
    form = LIVE_EMAIL.replace("Made-up Sender:", "Made-up Warehouse Desk:")
    assert kind_of(form) == "bol template (LVB)"


def test_live_mode_keeps_the_carrier_rule(live):
    email = "10-10-2030 09:15 Made-up DHL Desk:\nOnderwerp: Zending\nType verzoek: Hermeting\n"
    assert kind_of(email) == "Carrier message (DHL)"
    # a made-up name that only holds the letters is not the carrier
    name = LIVE_EMAIL.replace("Made-up Sender:", "Made-up Adhlan:")
    assert kind_of(name) == "bol template (LVB)"


def test_live_mode_whole_run_proposes_fields_and_completes_the_template(live):
    ticket = {
        "Call Number": "M0000 0001",
        "request": LIVE_EMAIL,
        "created": pd.Timestamp("2030-10-10"),
    }
    result = pipeline.run(ticket, LOOKUPS, {}, None)
    assert {k: v[0] for k, v in result["proposals"].items()} == {
        "Category": "Cat Meten",
        "Subcategory": "Sub Afmeting",
        "Operator Group": "BFC 2",  # 'Locatie: BFC2' is compound 'BFC 2' in CEVA's warehouse list
        "Call Type": "LVB",
        "Supplier": "100042-r",
    }
    assert result["check"]["complete"] is True
    assert [h["code"] for h in result["history"]] == result["codes"]


def test_fields_are_the_same_in_both_modes(monkeypatch):
    ticket = {"Call Number": None, "request": LIVE_EMAIL, "created": pd.NaT}
    export = pipeline.run(ticket, LOOKUPS, {}, None)["proposals"]
    monkeypatch.setattr(pipeline, "TEXT_MODE", "live")
    assert pipeline.run(ticket, LOOKUPS, {}, None)["proposals"] == export


# ---------------------------------------------------------------- reading the environment variable
@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, "export"), ("", "export"), ("  ", "export"), ("export", "export"), (" Live ", "live")],
)
def test_environment_variable_sets_the_mode(tmp_path, value, expected):
    done = run_python(
        "from ceva_helper.core import pipeline; print(pipeline.TEXT_MODE)", tmp_path, value
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == expected


def test_a_wrong_mode_is_refused_with_a_clear_error(tmp_path):
    done = run_python("from ceva_helper.core import pipeline", tmp_path, "liev")
    assert done.returncode != 0
    assert "must be 'export' or 'live'" in done.stderr


# ---------------------------------------------------------------- the guard for build and training
def test_guard_passes_in_export_mode_and_refuses_live_mode(monkeypatch):
    pipeline.require_export_mode("a test")
    monkeypatch.setattr(pipeline, "TEXT_MODE", "live")
    with pytest.raises(SystemExit) as stop:
        pipeline.require_export_mode("made_up_script.py")
    assert "made_up_script.py" in str(stop.value)
    assert "export text only" in str(stop.value)


@pytest.mark.parametrize(
    ("module", "command"),
    [
        ("ceva_helper.commands.build", "ceva-build"),
        ("ceva_helper.commands.train", "ceva-train"),
    ],
    ids=["ceva-build", "ceva-train"],
)
def test_build_and_training_scripts_refuse_live_mode(tmp_path, module, command):
    done = run_python(module, tmp_path, "live", as_module=True)
    assert done.returncode != 0
    assert "export text only" in done.stderr
    assert command in done.stderr
    assert list(tmp_path.iterdir()) == []  # nothing was made in the (empty) data folder
