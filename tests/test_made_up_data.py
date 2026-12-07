"""The whole helper on MADE-UP data: make the data, build, train the words model, run the engine.

Nothing here is real: ceva-made-up-data invents every ticket, email, name and number.
No Ollama is needed (the words model only), and everything is written to temporary test folders.
"""

import importlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import urllib.request
import zipfile
from contextlib import closing
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from ceva_helper import draft
from ceva_helper.commands import make_made_up_data
from ceva_helper.core import pipeline, settings
from ceva_helper.fields.field_model import FieldModel

ROOT = Path(__file__).resolve().parent.parent  # the code folder (the one with pyproject.toml)
APPS = settings.PACKAGE_DIR / "apps"  # the two Streamlit pages

TICKETS = 400  # small, so the test is quick; the made-up-only options below fit this size
SIM = "10 Simulated TOPdesk (Plan B)"
FILES = (
    "01 Tickets/2026-10-05 Logged tickets 2025-2026 (with Site).xlsx",
    "02 Request and Action text/2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv",
    "03 Reference/Suppliers V2.xlsx",
    "11 First message to colleague/first_message_to_colleague.parquet",
)
# openpyxl writes the save time into every xlsx file: that part may differ between two runs
SAVE_TIME = re.compile(rb"(<dcterms:(created|modified)[^>]*>)[^<]*(</dcterms:)")


def helper_script(name, data_dir, *args, test_start=None):
    """Run one helper command (its module) in a new Python on the made-up data folder, in export mode."""
    env = dict(os.environ, CEVA_DATA_DIR=str(data_dir), PYTHONDONTWRITEBYTECODE="1")
    for name_ in (
        "CEVA_TEXT_MODE",
        "CEVA_EMBED_MODEL",
        "CEVA_TICKETS_FILE",
        "CEVA_TEXT_FILE",
        "CEVA_TEST_START",
    ):
        env.pop(name_, None)
    if test_start:
        env["CEVA_TEST_START"] = test_start
    return subprocess.run(  # noqa: S603  (our own interpreter and our own scripts)
        [sys.executable, "-m", name, *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )


@pytest.fixture(scope="module")
def made_up(tmp_path_factory):
    """Made-up data, the simulated TOPdesk built from it and a words-only field model."""
    data = tmp_path_factory.mktemp("made_up") / "data"
    assert make_made_up_data.main(["--out", str(data), "--tickets", str(TICKETS)]) == 0
    built = helper_script("ceva_helper.commands.build", data)
    assert built.returncode == 0, built.stderr[-2000:]
    trained = helper_script(
        "ceva_helper.commands.train",
        data,
        "--words-only",
        "--min-support",
        "10",
        "--min-sub-train",
        "5",
        "--sub-min-support",
        "5",
    )
    assert trained.returncode == 0, trained.stderr[-2000:]
    return data, built.stdout, trained.stdout


def read_only(path):
    """Open a made-up SQLite file read-only; closing() makes sure Windows lets it go again."""
    return closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True))


def load_store(data):
    """Read the made-up simulated TOPdesk and helper store the way the app does."""
    sim = data / SIM
    with read_only(sim / "simulated_topdesk.sqlite") as db:
        inc = pd.read_sql(
            'SELECT "Call Number", "Date/time of creation", request FROM incidents', db
        )
    with read_only(sim / "helper_store.sqlite") as db:
        lk = {
            name: pd.read_sql(f"SELECT * FROM lookup_{name}", db)  # noqa: S608  (fixed names)
            for name in ("category", "subcategory", "site")
        }
        lines = pd.read_sql("SELECT * FROM product_lines", db, parse_dates=["created", "completed"])
        settings = pd.read_sql("SELECT * FROM settings", db).iloc[0]
    inc["created"] = pd.to_datetime(inc["Date/time of creation"])
    lookups = {k: dict(zip(v.iloc[:, 0], v["value"], strict=False)) for k, v in lk.items()}
    by_code = dict(list(lines.groupby("code")))
    return inc, lookups, by_code, settings


def same_content(a, b):
    """True when two made-up files are the same; for xlsx the save time is left out."""
    if a.suffix != ".xlsx":
        return a.read_bytes() == b.read_bytes()
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        if za.namelist() != zb.namelist():
            return False
        for name in za.namelist():
            one, two = za.read(name), zb.read(name)
            if name == "docProps/core.xml":
                one, two = SAVE_TIME.sub(rb"\1\3", one), SAVE_TIME.sub(rb"\1\3", two)
            if one != two:
                return False
    return True


# ---------------------------------------------------------------- the made-up files
def test_made_up_files_have_the_shape_of_the_export(made_up):
    data, _, _ = made_up
    for rel in FILES:
        assert (data / rel).is_file(), rel
    tickets = pd.read_excel(data / FILES[0], sheet_name="first line call")
    assert len(tickets) == TICKETS
    for column in ("Call Number", "Date/time of creation", "Completion Date", "Closure Code"):
        assert column in tickets.columns
    assert tickets["Call Number"].str.startswith("M0000 ").all()  # made-up ticket numbers
    text = pd.read_csv(data / FILES[1], dtype=str, encoding="utf-8-sig")
    assert list(text.columns) == ["naam", "verzoek", "actie"]
    assert set(text["naam"]) == set(tickets["Call Number"])


def test_the_same_seed_gives_the_same_files(tmp_path):
    for name in ("a", "b"):
        assert make_made_up_data.main(["--out", str(tmp_path / name), "--tickets", "60"]) == 0
    other = ["--out", str(tmp_path / "c"), "--tickets", "60", "--seed", "7"]
    assert make_made_up_data.main(other) == 0
    for rel in FILES:
        assert same_content(tmp_path / "a" / rel, tmp_path / "b" / rel), rel
    # the csv and the parquet file are the same to the last byte
    for rel in (FILES[1], FILES[3]):
        assert (tmp_path / "a" / rel).read_bytes() == (tmp_path / "b" / rel).read_bytes()
    # another seed gives other tickets
    assert not same_content(tmp_path / "a" / FILES[1], tmp_path / "c" / FILES[1])


# ---------------------------------------------------------------- build and training
def test_the_build_makes_both_stores_and_scores_the_engine(made_up):
    data, built, _ = made_up
    assert (data / SIM / "simulated_topdesk.sqlite").is_file()
    assert (data / SIM / "helper_store.sqlite").is_file()
    assert f"simulated TOPdesk: {TICKETS} tickets" in built
    assert '"test_from": "2026-07-01"' in built
    assert '"fields"' in built and '"Category"' in built


def test_the_made_up_operator_groups_agree_with_the_warehouse_list(made_up):
    # the made-up agents save the compound names of lists/warehouses.py, so the warehouse
    # list (looked at first) and the learned spellings give the saved value
    _, built, _ = made_up
    summary = json.loads(built[built.index("{", built.index("done in")) :])  # the JSON at the end
    assert summary["fields"]["Operator Group"]["right_when_proposed"] >= 95.0


def test_training_saves_a_model_the_helper_can_load(made_up):
    data, _, trained = made_up
    assert "Our rules alone" in trained
    assert "Rules + words model (B with C)" in trained
    assert "meaning" not in trained.split("Helper on", 1)[1]  # --words-only: no meaning model
    _, _, _, settings = load_store(data)
    model, reason = FieldModel.load(data / SIM / "field_model.joblib", settings["test_start"])
    assert model is not None, reason
    assert not model.has_meaning
    assert model.b["scores"]["active_method"] == "Rules + words model (B with C)"


# ---------------------------------------------------------------- the engine on made-up tickets
def test_the_engine_runs_on_made_up_test_tickets(made_up):
    data, _, _ = made_up
    inc, lookups, by_code, settings = load_store(data)
    test = inc[inc["created"] >= settings["test_start"]].head(25)
    assert len(test) == 25
    model, reason = FieldModel.load(data / SIM / "field_model.joblib", settings["test_start"])
    assert model is not None, reason
    with_category = 0
    for _, ticket in test.iterrows():
        plain = pipeline.run(ticket, lookups, by_code, settings["zero_code"])
        both = pipeline.run(ticket, lookups, by_code, settings["zero_code"], field_model=model)
        assert set(plain) == set(both)
        assert plain["codes"] and settings["zero_code"] not in plain["codes"]
        assert [h["code"] for h in plain["history"]] == plain["codes"]
        assert plain["model"] is None and both["model"] is not None
        assert model.note == ""  # the words model never needs Ollama
        with_category += "Category" in both["proposals"]
    assert with_category > 0


def test_the_build_wants_the_test_start_as_year_month_day(tmp_path):
    # 01-07-2026 would be read as 7 January without an error, so the build refuses it
    data = tmp_path / "data"
    assert make_made_up_data.main(["--out", str(data), "--tickets", "60"]) == 0
    built = helper_script("ceva_helper.commands.build", data, test_start="01-07-2026")
    assert built.returncode != 0
    assert "CEVA_TEST_START is not a date" in built.stderr
    assert not (data / SIM / "helper_store.sqlite").exists()


def test_the_build_stops_plainly_when_no_ticket_is_left_to_test_on(tmp_path):
    data = tmp_path / "data"
    assert make_made_up_data.main(["--out", str(data), "--tickets", "60"]) == 0
    built = helper_script("ceva_helper.commands.build", data, test_start="2027-01-01")
    assert built.returncode != 0
    assert "No ticket was created on or after CEVA_TEST_START" in built.stderr
    assert "Traceback" not in built.stderr
    assert not (data / SIM / "helper_store.sqlite").exists()


def test_only_the_ask_drops_a_sign_off_line_with_the_hidden_name():
    message = "Hi,\nCan you look for these items?\nThanks\n[name]"
    assert draft.only_the_ask(message) == "Can you look for these items?"
    assert draft.SIGN_OFF.match("[name]") and draft.SIGN_OFF.match("Kind regards, [name]")


@pytest.mark.parametrize(
    "line", ["[name]", "[name],", " [name]. ", "[NAME]!", "Kind regards, [name]", "Thanks"]
)
def test_a_line_with_only_the_hidden_name_is_a_sign_off(line):
    assert draft.SIGN_OFF.match(line)


@pytest.mark.parametrize(
    "line",
    [
        "[name], could you check the stock for these items?",
        "[name] can you look for this item please?",
        "Could you ask [name] to count it?",
    ],
)
def test_a_question_that_starts_with_the_hidden_name_is_kept(line):
    assert not draft.SIGN_OFF.match(line)


def test_only_the_ask_keeps_a_question_that_starts_with_the_hidden_name():
    message = "[name], could you please check the stock of these 3 items?\nKind regards,\n[name]"
    assert (
        draft.only_the_ask(message) == "[name], could you please check the stock of these 3 items?"
    )


# ---------------------------------------------------------------- the agent card app
@pytest.fixture
def app_on_fake_api(monkeypatch, keep_process_state):
    """The app with the fake TOPdesk switched on.

    This is the tests' own door: the app offers no made-up tickets otherwise. The tickets still
    come through the API client, like the real ones.
    """
    monkeypatch.setenv("CEVA_APP_REHEARSAL", "1")
    monkeypatch.setattr(urllib.request, "_opener", None)  # the app installs a no-proxy opener
    monkeypatch.setattr(draft, "OLLAMA_URL", "http://127.0.0.1:9")  # no Ollama: the draft stays off
    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


@pytest.fixture
def app_on_made_up_data(made_up, monkeypatch, app_on_fake_api):
    """As app_on_fake_api, with settings.py pointed at the made-up folder.

    That folder holds the words-only model of ceva-train. Everything is put back after the test.
    """
    data, _, _ = made_up
    monkeypatch.setenv("CEVA_DATA_DIR", str(data))
    importlib.reload(settings)  # SIM_DIR (where the app looks for field_model.joblib) follows
    yield data
    monkeypatch.delenv("CEVA_DATA_DIR")
    importlib.reload(settings)  # back to the defaults for the other tests
    st.cache_resource.clear()


def read_fake_tickets(at):
    """Switch the fake TOPdesk on in the connect form and press 'Read the tickets'."""
    at.sidebar.checkbox(key="live_fake").check().run()
    [read] = [b for b in at.sidebar.button if b.label == "Read the tickets"]
    return read.click().run()


def test_every_page_of_the_app_runs_on_tickets_read_through_the_api(app_on_fake_api):
    at = AppTest.from_file(str(APPS / "agent_card.py"), default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    assert not any(c.value.startswith("Helper:") for c in at.caption)  # no tickets read yet
    at = read_fake_tickets(at)
    assert not at.exception, [e.value for e in at.exception]
    assert any(c.value.startswith("Helper:") for c in at.caption)  # the proposals are shown
    for page in ("Agent card (steps 1 to 7)", "Results on unseen tickets"):
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, (page, [e.value for e in at.exception])


def test_the_trained_model_of_the_data_folder_is_used_on_api_tickets(app_on_made_up_data):
    at = AppTest.from_file(str(APPS / "agent_card.py"), default_timeout=120).run()
    at = read_fake_tickets(at)
    assert not at.exception, [e.value for e in at.exception]
    assert any(c.value.startswith("Helper:") for c in at.caption)
    assert not any("rules only" in c.value for c in at.sidebar.caption)  # the model was found
