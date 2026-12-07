"""The "Live from TOPdesk" source of the dashboard, on the made-up fake TOPdesk (no client data)."""

from pathlib import Path

import pytest
from streamlit import config
from streamlit.testing.v1 import AppTest

from ceva_helper.core import pipeline

APP = str(Path(__file__).resolve().parents[1] / "eval_dashboard.py")


@pytest.fixture(autouse=True)
def restore_text_mode(monkeypatch):
    """Reading switches the whole process to a text mode; put it back after each test."""
    monkeypatch.setattr(pipeline, "TEXT_MODE", "export")
    monkeypatch.setenv("CEVA_TEXT_MODE", "export")


@pytest.fixture
def address(request):
    old = config.get_option("server.address")
    config.set_option("server.address", request.param)
    yield
    config.set_option("server.address", old)


def open_live():
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.segmented_control(key="source").set_value("Live from TOPdesk").run()
    return at


@pytest.mark.parametrize("address", [None, "0.0.0.0"], indirect=True)  # noqa: S104
def test_live_view_refuses_a_page_that_others_can_reach(address):
    at = open_live()
    assert not at.exception
    assert any("this laptop only" in e.value for e in at.error)
    assert not at.text_input  # no login boxes


@pytest.mark.parametrize("address", ["127.0.0.1"], indirect=True)
def test_live_view_on_the_fake_topdesk_shows_coverage_and_f1(address):
    at = open_live()
    at.checkbox(key="live_fake").check().run()
    at.button[0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Tickets read"] == "120"
    assert metrics["Category micro F1"].endswith("%")
    assert any("not real results" in w.value for w in at.warning)


@pytest.mark.parametrize("address", ["127.0.0.1"], indirect=True)
def test_forget_drops_the_login_and_the_results(address):
    at = open_live()
    at.text_input(key="live_token").input("secret-token").run()
    at.checkbox(key="live_fake").check().run()
    at.button[0].click().run()
    at.button[1].click().run()
    assert at.text_input(key="live_token").value == ""
    assert not at.metric
