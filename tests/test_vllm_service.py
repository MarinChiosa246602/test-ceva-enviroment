"""Tests of the vLLM service of the platform (decision 0011): one named host may be the draft server.

On the platform the model server is its own container (ceva-vllm), so VLLM_URL cannot be 127.0.0.1.
CEVA_VLLM_TRUSTED_HOSTS names the one service allowed instead. These tests check that this is the
only thing that changed: the default is still this laptop only, only a plain service name is
accepted, only VLLM_URL may use it (never OLLAMA_URL), and every place that guards the address
agrees. Made-up emails only; no vLLM and no Ollama (every call is a small fake).
"""

import io
import json
import os
import subprocess
import sys
import urllib.request

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from ceva_helper import draft
from ceva_helper.commands import check_setup, measure_speed
from ceva_helper.core import settings

APPS = settings.PACKAGE_DIR / "apps"
SERVICE = "http://ceva-vllm:8000"
MODEL = "Qwen/Qwen3-8B-AWQ"
SENTENCE = "Could you please check if the items are still in the warehouse?"


class FakeResponse(io.BytesIO):
    """A urlopen() answer with the context manager the code uses."""

    def __enter__(self):
        """Enter the with block."""
        return self

    def __exit__(self, *exc):
        """Leave the with block."""
        return False


@pytest.fixture
def default_opener(monkeypatch):
    """The guard installs a no-proxy opener; pytest puts urllib's own back after the test."""
    monkeypatch.setattr(urllib.request, "_opener", None)


@pytest.fixture
def platform(monkeypatch, default_opener):
    """The settings of the stack: vLLM writes the draft, at ceva-vllm, which is trusted."""
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(settings, "DRAFT_MODEL", MODEL)
    monkeypatch.setattr(settings, "VLLM_URL", SERVICE)
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ("ceva-vllm",))


# ---------------------------------------------------------------- the setting itself
def test_by_default_no_host_is_trusted():
    assert settings.VLLM_TRUSTED_HOSTS == ()  # conftest removed CEVA_VLLM_TRUSTED_HOSTS
    assert not settings.vllm_host_ok(SERVICE)
    assert settings.vllm_host_ok("http://127.0.0.1:8000")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ()),
        ("   ", ()),
        ("ceva-vllm", ("ceva-vllm",)),
        (" CEVA-vllm ", ("ceva-vllm",)),
        ("ceva-vllm,vllm2", ("ceva-vllm", "vllm2")),
        ("ceva-vllm vllm2,,", ("ceva-vllm", "vllm2")),
    ],
)
def test_the_trusted_hosts_are_plain_service_names(text, expected):
    assert settings._trusted_hosts(text) == expected  # noqa: SLF001


@pytest.mark.parametrize(
    "text",
    [
        "example.com",  # a dot: could be an internet name
        "ceva-vllm.svc.cluster.local",
        "10.1.2.3",  # an address
        "2130706433",  # all digits: an address in disguise
        "0x08080808",  # hex: the resolver reads it as 8.8.8.8
        "0x7f000001",
        "0177",  # octal-looking digits
        "-vllm",
        "vllm-",
        "ceva_vllm",
        "ceva-vllm:8000",  # a port is not part of the name
        "http://ceva-vllm",
        "ceva-vllm/evil",
        "evil@ceva-vllm",
        "ceva-vllm,evil.example",  # one bad name in the list stops everything
    ],
)
def test_anything_but_a_plain_service_name_stops_the_start(text):
    with pytest.raises(SystemExit, match="CEVA_VLLM_TRUSTED_HOSTS"):
        settings._trusted_hosts(text)  # noqa: SLF001


def test_the_setting_is_read_from_the_environment(tmp_path):
    code = "from ceva_helper.core import settings\nprint(settings.VLLM_TRUSTED_HOSTS)\n"
    base = {name: value for name, value in os.environ.items() if not name.startswith("CEVA_")} | {
        "CEVA_DATA_DIR": str(tmp_path / "data"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    def run(**env):
        return subprocess.run(  # noqa: S603  (our own interpreter and our own code)
            [sys.executable, "-c", code],
            cwd=tmp_path,
            env=base | env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    good = run(CEVA_VLLM_TRUSTED_HOSTS="ceva-vllm")
    assert good.returncode == 0, good.stderr[-500:]
    assert good.stdout.strip() == "('ceva-vllm',)"
    bad = run(CEVA_VLLM_TRUSTED_HOSTS="evil.example")
    assert bad.returncode != 0
    assert "CEVA_VLLM_TRUSTED_HOSTS has 'evil.example'" in bad.stderr


# ---------------------------------------------------------------- what the guard lets through
def test_the_guard_accepts_the_trusted_service_and_nothing_else(monkeypatch, platform):
    settings.local_ollama_only()  # ceva-vllm is trusted: fine
    assert settings.draft_server_problem() is None
    assert urllib.request._opener is not None  # the no-proxy opener is installed  # noqa: SLF001
    for url in (
        "http://ceva-vllm.evil.example:8000",  # a longer name is another host
        "http://evil.example:8000",
        "http://10.1.2.3:8000",
        "http://ceva-vllm@evil.example:8000",  # the host here is evil.example
    ):
        monkeypatch.setattr(settings, "VLLM_URL", url)
        with pytest.raises(SystemExit, match="not this laptop"):
            settings.local_ollama_only()
        assert settings.draft_server_problem() == "VLLM_URL is not this laptop, so no draft", url


def test_the_trusted_host_is_never_good_for_ollama(monkeypatch, platform):
    """Only the draft's vLLM may be a service name: the meaning model's Ollama stays on this laptop."""
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://ceva-vllm:11434")
    with pytest.raises(SystemExit, match="OLLAMA_URL is http://ceva-vllm:11434"):
        settings.local_ollama_only()
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "ollama")
    assert settings.draft_server_problem() == "OLLAMA_URL is not this laptop, so no draft"
    with pytest.raises(SystemExit, match="not this laptop"):
        settings.local_ollama_only(
            "http://ceva-vllm:11434"
        )  # an address given is checked as Ollama's


def test_without_the_setting_the_service_name_is_refused(monkeypatch, platform):
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ())
    with pytest.raises(SystemExit, match=f"VLLM_URL is {SERVICE}, which is not this laptop"):
        settings.local_ollama_only()
    assert settings.draft_server_problem() == "VLLM_URL is not this laptop, so no draft"


def test_the_other_places_that_guard_the_address_agree(monkeypatch, platform):
    measure_speed.stay_local()  # the speed test
    monkeypatch.setattr(measure_speed, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(measure_speed, "VLLM_URL", SERVICE)
    monkeypatch.setattr(measure_speed, "VLLM_TRUSTED_HOSTS", ("ceva-vllm",))
    measure_speed.stay_local()
    monkeypatch.setattr(measure_speed, "VLLM_TRUSTED_HOSTS", ())
    with pytest.raises(SystemExit, match="not this laptop"):
        measure_speed.stay_local()

    asked = []

    class Opener:
        def open(self, url, timeout=0):
            asked.append(url)
            return FakeResponse(json.dumps({"data": [{"id": MODEL}]}).encode())

    monkeypatch.setattr(check_setup.urllib.request, "build_opener", lambda *handlers: Opener())
    monkeypatch.setattr(check_setup, "VLLM_URL", SERVICE)
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ())
    assert check_setup.vllm_models() is None  # not trusted here: never asked
    assert asked == []
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ("ceva-vllm",))
    assert check_setup.vllm_models() == [MODEL]
    assert asked == [f"{SERVICE}/v1/models"]


# ---------------------------------------------------------------- the page on the platform
def test_the_page_writes_the_draft_with_the_vllm_service(monkeypatch, platform, keep_process_state):
    seen = []

    def fake_urlopen(request, timeout=0):
        url = request if isinstance(request, str) else request.full_url
        seen.append(url)
        if url == f"{SERVICE}/v1/models":
            return FakeResponse(json.dumps({"data": [{"id": MODEL}]}).encode())
        if url == f"{SERVICE}/v1/chat/completions":
            message = {"role": "assistant", "content": json.dumps({"english": SENTENCE})}
            answer = {"choices": [{"message": message, "finish_reason": "stop"}], "usage": {}}
            return FakeResponse(json.dumps(answer).encode())
        raise OSError("not part of this test")  # for example the meaning model

    monkeypatch.setenv("CEVA_APP_REHEARSAL", "1")
    monkeypatch.setattr(draft, "BACKEND", "vllm")
    monkeypatch.setattr(draft, "VLLM_URL", SERVICE)
    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    st.cache_resource.clear()
    try:
        at = AppTest.from_file(str(APPS / "agent_card.py"), default_timeout=120).run()
        at.sidebar.checkbox(key="live_fake").check().run()
        [read] = [b for b in at.sidebar.button if b.label == "Read the tickets"]
        at = read.click().run()
        at = at.sidebar.radio[0].set_value("TOPdesk view (simulated)").run()
        assert not at.exception, [e.value for e in at.exception]
        assert not [i for i in at.info if "The draft is off" in i.value]  # the guard let it through
        [button] = [b for b in at.button if b.label.startswith("Write the draft with")]
        assert button.label == "Write the draft with Qwen3-8B-AWQ"
        assert not button.disabled
        at = button.click().run()
        assert not at.exception, [e.value for e in at.exception]
        assert f"{SERVICE}/v1/chat/completions" in seen
        assert [t.value for t in at.text_area if t.label.startswith("Draft by Qwen3-8B-AWQ")]
        assert not [u for u in seen if not u.startswith(SERVICE)]  # nothing went anywhere else
    finally:
        st.cache_resource.clear()
