"""Tests of the two draft buttons of the agent card (one per local model).

The page is run with Streamlit's AppTest on the made-up fake TOPdesk. No Ollama: its answers are a
small fake that records which model was asked, so the tests see that each button asks its own model.
"""

import io
import json
import urllib.error
import urllib.request

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from ceva_helper import draft
from ceva_helper.core import settings

APPS = settings.PACKAGE_DIR / "apps"
PAGE = "TOPdesk view (simulated)"  # the page with the message to the warehouse colleague
EIGHT = settings.MINISTRAL_8B_DRAFT_MODEL
FOURTEEN = settings.DEFAULT_DRAFT_MODEL
SENTENCE = "Could you please check if the items are still in the warehouse?"


class FakeResponse(io.BytesIO):
    """A urlopen() answer with the context manager the code uses."""

    def __enter__(self):
        """Enter the with block."""
        return self

    def __exit__(self, *exc):
        """Leave the with block."""
        return False


def answer(obj):
    """A fake Ollama answer holding this JSON object."""
    return FakeResponse(json.dumps(obj).encode())


@pytest.fixture
def ollama(monkeypatch, keep_process_state):
    """The agent card on the fake TOPdesk, with a made-up Ollama that has the models in `installed`.

    Returns (installed, asked): the list of installed tags, which a test may change, and the list of
    the models the page asked for a draft.
    """
    installed = [EIGHT, FOURTEEN]
    asked = []

    def fake_urlopen(request, timeout=0):
        url = request if isinstance(request, str) else request.full_url
        if url.endswith("/api/tags"):
            return answer({"models": [{"name": tag} for tag in installed]})
        if url.endswith("/api/chat"):
            body = json.loads(request.data)
            asked.append(body["model"])
            return answer({"message": {"content": json.dumps({"english": SENTENCE})}})
        raise urllib.error.URLError("not part of this test")  # for example the meaning model

    monkeypatch.setenv("CEVA_APP_REHEARSAL", "1")
    monkeypatch.setattr(urllib.request, "_opener", None)
    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    st.cache_resource.clear()
    yield installed, asked
    st.cache_resource.clear()


def open_page():
    """The agent card, the fake tickets read, on the page with the draft."""
    at = AppTest.from_file(str(APPS / "agent_card.py"), default_timeout=120).run()
    at.sidebar.checkbox(key="live_fake").check().run()
    [read] = [b for b in at.sidebar.button if b.label == "Read the tickets"]
    at = read.click().run()
    return at.sidebar.radio[0].set_value(PAGE).run()


def buttons(at):
    """The draft buttons by label."""
    return {b.label: b for b in at.button if b.label.startswith("Write the draft with")}


def drafts(at):
    """The drafts shown, by the model named in their label."""
    return {t.label.split(" (")[0]: t.value for t in at.text_area if t.label.startswith("Draft by")}


def test_the_settings_name_the_two_ministral_models():
    assert settings.draft_buttons() == (("Ministral 3 8B", EIGHT), ("Ministral 3 14B", FOURTEEN))
    assert EIGHT == "hf.co/mistralai/Ministral-3-8B-Instruct-2512-GGUF:Q4_K_M"
    assert FOURTEEN == "hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M"


def test_with_vllm_there_is_one_button_for_the_draft_model(monkeypatch):
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(settings, "DRAFT_MODEL", "Qwen/Qwen3-8B")
    assert settings.draft_buttons() == (("Qwen3-8B", "Qwen/Qwen3-8B"),)


def test_each_button_asks_its_own_model_and_both_drafts_stay(ollama):
    _installed, asked = ollama
    at = open_page()
    assert not at.exception, [e.value for e in at.exception]
    assert sorted(buttons(at)) == [
        "Write the draft with Ministral 3 14B",
        "Write the draft with Ministral 3 8B",
    ]
    assert not any(b.disabled for b in buttons(at).values())
    assert asked == [] and drafts(at) == {}  # nothing is written until a button is pressed

    at = buttons(at)["Write the draft with Ministral 3 8B"].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert asked == [EIGHT]
    assert list(drafts(at)) == ["Draft by Ministral 3 8B"]
    assert SENTENCE in drafts(at)["Draft by Ministral 3 8B"]

    at = buttons(at)["Write the draft with Ministral 3 14B"].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert asked == [EIGHT, FOURTEEN]
    assert sorted(drafts(at)) == [
        "Draft by Ministral 3 14B",
        "Draft by Ministral 3 8B",
    ]  # side by side


def test_a_model_that_is_not_installed_has_a_disabled_button(ollama):
    installed, asked = ollama
    installed.remove(FOURTEEN)
    at = open_page()
    assert not at.exception, [e.value for e in at.exception]
    found = buttons(at)
    assert found["Write the draft with Ministral 3 14B"].disabled
    assert not found["Write the draft with Ministral 3 8B"].disabled
    assert any(f"ollama pull {FOURTEEN}" in c.value for c in at.caption)
    at = found["Write the draft with Ministral 3 8B"].click().run()
    assert asked == [EIGHT]


def test_without_any_model_the_page_says_which_models_it_needs(ollama):
    installed, asked = ollama
    installed.clear()
    at = open_page()
    assert not at.exception, [e.value for e in at.exception]
    assert buttons(at) == {}
    text = " ".join(i.value for i in at.info)
    assert "Ministral 3 8B" in text and "Ministral 3 14B" in text
    assert asked == []


def test_a_new_draft_replaces_the_text_the_agent_edited(ollama):
    _installed, asked = ollama
    at = open_page()
    at = buttons(at)["Write the draft with Ministral 3 8B"].click().run()
    [box] = [t for t in at.text_area if t.label.startswith("Draft by Ministral 3 8B")]
    at = box.set_value("MY EDIT").run()
    assert drafts(at)["Draft by Ministral 3 8B"] == "MY EDIT"
    at = buttons(at)["Write the draft with Ministral 3 8B"].click().run()  # write it again
    assert asked == [EIGHT, EIGHT]
    assert SENTENCE in drafts(at)["Draft by Ministral 3 8B"]  # the new draft, not the old edit


def test_a_model_that_drops_the_connection_does_not_stop_the_page(ollama, monkeypatch):
    import http.client

    _installed, asked = ollama
    real = draft.urllib.request.urlopen

    def flaky(request, timeout=0):
        is_chat = not isinstance(request, str) and request.full_url.endswith("/api/chat")
        if is_chat and json.loads(request.data)["model"] == FOURTEEN:
            asked.append(FOURTEEN)
            raise http.client.RemoteDisconnected("closed")
        return real(request, timeout)

    monkeypatch.setattr(draft.urllib.request, "urlopen", flaky)
    at = open_page()
    at = buttons(at)["Write the draft with Ministral 3 14B"].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert asked == [FOURTEEN]  # one request: no second one after the failure
    assert any("No safe draft from Ministral 3 14B" in w.value for w in at.warning)
    at = buttons(at)["Write the draft with Ministral 3 8B"].click().run()  # the other model works
    assert not at.exception and "Draft by Ministral 3 8B" in drafts(at)


def test_the_draft_shows_the_real_eans_unless_they_are_set_to_hidden(ollama, monkeypatch):
    """The agent copies the draft to the colleague, so it needs the EANs (CEVA_HIDE_EANS=1 hides them)."""
    ean = "8712345678901"
    drafted = {
        "draft": f"Hi,\n\nCould you please re-measure the items?\n\nEAN/SKU:\n{ean}",
        "examples": 0,
        "seconds": 1.0,
        "problems": [],
    }
    monkeypatch.setattr(draft, "first_message", lambda *args, **kwargs: drafted)
    at = open_page()
    [button] = [b for b in at.button if b.label == "Write the draft with Ministral 3 8B"]
    at = button.click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert drafts(at)["Draft by Ministral 3 8B"].endswith(ean)
    assert "[13-digit number hidden]" not in drafts(at)["Draft by Ministral 3 8B"]


def shown_text(at):
    """Every text the page shows, in one string (plain text, markdown, captions and text boxes)."""
    parts = []
    for kind in ("text", "markdown", "caption", "text_area"):
        parts += [str(getattr(el, "value", "")) for el in at.get(kind)]
    return "\n".join(parts)


def test_the_email_text_shows_the_real_eans_unless_they_are_set_to_hidden(ollama, monkeypatch):
    import re

    ean = re.compile(r"(?<!\d)\d{13}(?!\d)")
    shown = shown_text(open_page())
    real = ean.findall(shown)
    assert real, "the made-up live email has 13-digit numbers: they are shown"
    assert "[13-digit number hidden]" not in shown
    monkeypatch.setattr(settings, "HIDE_EANS", True)
    hidden = shown_text(open_page())
    leaks = [hidden[max(0, m.start() - 70) : m.end() + 20] for m in ean.finditer(hidden)]
    assert not leaks, leaks
    assert "[13-digit number hidden]" in hidden


def test_hiding_the_eans_also_hides_them_in_the_draft(ollama, monkeypatch):
    ean = "8712345678901"
    drafted = {
        "draft": f"Hi,\n\nEAN/SKU:\n{ean}",
        "examples": 0,
        "seconds": 1.0,
        "problems": [],
    }
    monkeypatch.setattr(draft, "first_message", lambda *args, **kwargs: drafted)
    monkeypatch.setattr(settings, "HIDE_EANS", True)
    at = open_page()
    [button] = [b for b in at.button if b.label == "Write the draft with Ministral 3 8B"]
    at = button.click().run()
    assert not at.exception, [e.value for e in at.exception]
    text = drafts(at)["Draft by Ministral 3 8B"]
    assert ean not in text and "[13-digit number hidden]" in text
