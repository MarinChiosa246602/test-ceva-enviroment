"""The password check in front of the pages (apps/login.py): closed until the right password.

The pages are run with Streamlit's AppTest. No ticket is read: the point is that on a server
nothing of the page is drawn before the right password, and that a laptop is not asked for one.
"""

import time
import types

import pytest
import streamlit as st
from streamlit import config
from streamlit.proto.TextInput_pb2 import TextInput
from streamlit.testing.v1 import AppTest

from ceva_helper.apps import login
from ceva_helper.core.settings import PACKAGE_DIR

APPS = PACKAGE_DIR / "apps"
PAGES = ["agent_card.py", "topdesk_page.py"]
SECRET = "correct horse battery staple"  # noqa: S105  (a made-up test password)


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """No password and no recorded wrong tries at the start; the address option put back."""
    monkeypatch.delenv("CEVA_APP_PASSWORD", raising=False)
    monkeypatch.setattr(login, "DELAY", 0.0)  # do not wait a second per wrong password
    old = config.get_option("server.address")
    st.cache_resource.clear()
    yield
    config.set_option("server.address", old)
    st.cache_resource.clear()


def run(page):
    return AppTest.from_file(str(APPS / page), default_timeout=120).run()


def type_password(at, text):
    at.text_input[0].set_value(text)
    [button] = [b for b in at.button if b.label == "Log in"]
    return button.click().run()


@pytest.mark.parametrize("page", PAGES)
def test_a_laptop_without_a_password_opens_at_once(page):
    at = run(page)
    assert not at.exception, [e.value for e in at.exception]
    assert not [b for b in at.button if b.label == "Log in"]
    assert at.sidebar.radio or at.sidebar.text_input  # the page itself is drawn


@pytest.mark.parametrize("page", PAGES)
def test_with_a_password_only_the_password_box_is_drawn(page, monkeypatch):
    monkeypatch.setenv("CEVA_APP_PASSWORD", SECRET)
    at = run(page)
    assert not at.exception, [e.value for e in at.exception]
    assert [b.label for b in at.button] == ["Log in"]
    assert at.text_input[0].proto.type == TextInput.PASSWORD  # the typing is hidden
    # nothing of the page: no sidebar, no radio, no data
    assert not at.sidebar.radio and not at.sidebar.text_input and not at.sidebar.button
    assert SECRET not in str(at)  # the password is not drawn anywhere


def test_a_wrong_password_is_refused_and_the_page_stays_closed(monkeypatch):
    monkeypatch.setenv("CEVA_APP_PASSWORD", SECRET)
    at = type_password(run("agent_card.py"), "wrong")
    assert [e.value for e in at.error] == ["Wrong password."]
    assert not at.sidebar.radio
    at = type_password(at, SECRET + " ")  # the right password plus a space is wrong
    assert [e.value for e in at.error] == ["Wrong password."]
    at = type_password(at, "")
    assert [e.value for e in at.error] == ["Wrong password."]
    assert not at.sidebar.radio


@pytest.mark.parametrize("page", PAGES)
def test_the_right_password_opens_the_page_and_log_out_closes_it(page, monkeypatch):
    monkeypatch.setenv("CEVA_APP_PASSWORD", SECRET)
    at = type_password(run(page), SECRET)
    assert not at.exception, [e.value for e in at.exception]
    assert not [b for b in at.button if b.label == "Log in"]
    assert at.sidebar.radio or at.sidebar.text_input  # the page is drawn
    [out] = [b for b in at.sidebar.button if b.label == "Log out"]
    at = out.click().run()
    assert [b.label for b in at.button] == ["Log in"]  # closed again


def test_too_many_wrong_passwords_lock_the_login_even_for_the_right_one(monkeypatch):
    monkeypatch.setenv("CEVA_APP_PASSWORD", SECRET)
    at = run("agent_card.py")
    for _ in range(login.MAX_TRIES):
        at = type_password(at, "guess")
        assert [e.value for e in at.error] == ["Wrong password."]
    at = type_password(at, SECRET)  # the right password, but the login is locked
    assert "Too many wrong passwords" in at.error[0].value
    assert not at.sidebar.radio
    # the tries are counted for the whole server, so a new session is locked too
    other = type_password(run("agent_card.py"), SECRET)
    assert "Too many wrong passwords" in other.error[0].value


def test_old_wrong_passwords_are_forgotten_after_the_window(monkeypatch):
    monkeypatch.setenv("CEVA_APP_PASSWORD", SECRET)
    clock = {"now": 1000.0}
    # only the clock of login.py is replaced, not the time module of the whole process
    monkeypatch.setattr(login, "time", types.SimpleNamespace(monotonic=lambda: clock["now"]))
    login._failures().extend([clock["now"]] * login.MAX_TRIES)
    assert login.locked()
    clock["now"] += login.WINDOW + 1
    assert not login.locked()


def test_a_network_address_without_a_password_shows_no_page(monkeypatch):
    config.set_option("server.address", "0.0.0.0")  # noqa: S104  (a network address)
    at = run("agent_card.py")
    assert not at.exception, [e.value for e in at.exception]
    assert "needs a password" in at.error[0].value
    assert not at.sidebar.radio and not at.sidebar.text_input
    assert not [b for b in at.button if b.label == "Log in"]  # nothing to log in to


def test_an_address_that_was_never_set_counts_as_open_to_the_network():
    # a start that skips apps/launch.py (a hand-typed "streamlit run") leaves it unset, and
    # Streamlit then listens on every interface
    config.set_option("server.address", None)
    at = run("agent_card.py")
    assert not at.exception, [e.value for e in at.exception]
    assert "needs a password" in at.error[0].value
    assert not at.sidebar.radio and not at.sidebar.text_input


@pytest.mark.parametrize("page", PAGES)
def test_the_deployed_combination_network_address_and_password(page, monkeypatch):
    config.set_option("server.address", "0.0.0.0")  # noqa: S104  (what the platform sets)
    monkeypatch.setenv("CEVA_APP_PASSWORD", SECRET)
    at = run(page)
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error
    assert [b.label for b in at.button] == ["Log in"]  # only the password box
    assert not at.sidebar.radio and not at.sidebar.text_input
    at = type_password(at, "wrong")
    assert [e.value for e in at.error] == ["Wrong password."]
    at = type_password(at, SECRET)
    assert not at.exception, [e.value for e in at.exception]
    assert at.sidebar.radio or at.sidebar.text_input  # the page is open after the right password


def test_the_values_that_the_documentation_promises():
    # the autouse fixture sets DELAY to 0, so the real value is read from a fresh import
    import importlib

    fresh = importlib.reload(login)
    assert (fresh.MAX_TRIES, fresh.WINDOW, fresh.DELAY) == (5, 60.0, 1.0)


def test_a_wrong_password_waits_before_it_answers(monkeypatch):
    monkeypatch.setenv("CEVA_APP_PASSWORD", SECRET)
    monkeypatch.setattr(login, "DELAY", 1.0)
    slept = []
    monkeypatch.setattr(
        login, "time", types.SimpleNamespace(monotonic=time.monotonic, sleep=slept.append)
    )
    at = type_password(run("agent_card.py"), "wrong")
    assert [e.value for e in at.error] == ["Wrong password."]
    assert slept == [1.0]


def test_a_loopback_address_without_a_password_still_opens(monkeypatch):
    config.set_option("server.address", "127.0.0.1")
    at = run("agent_card.py")
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error
    assert at.sidebar.radio


def test_a_password_with_a_byte_that_is_not_utf8_still_compares(monkeypatch):
    # Linux keeps such a byte in the environment as a lone surrogate; encoding it must not raise
    # an error (the page would show it, with the character, to every visitor)
    odd = bytes([97, 98, 99, 255, 100, 101, 102]).decode(
        "utf-8", "surrogateescape"
    )  # abc, 0xff, def
    assert login.check(odd, odd)
    assert not login.check("abcdef", odd)
    monkeypatch.setenv("CEVA_APP_PASSWORD", odd)
    at = type_password(run("agent_card.py"), "wrong")
    assert not at.exception, [e.value for e in at.exception]
    assert [e.value for e in at.error] == ["Wrong password."]


def test_the_password_comparison_is_exact():
    assert login.check(SECRET, SECRET)
    assert not login.check(SECRET.upper(), SECRET)
    assert not login.check("", SECRET)
    assert login.check("pässwörd", "pässwörd")  # not only ASCII
    assert not login.check("pässwörd", "passwoerd")
