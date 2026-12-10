"""Tests of the two vLLM services of the platform, one per draft button (decision 0011).

CEVA_VLLM_SERVERS names one vLLM server per model: the agent card gets one button per server and each
button asks its own server. The privacy guard checks every address, and the stack file and the settings
must agree with each other. Made-up emails only; no vLLM (every call is a small fake).
"""

import io
import json
import urllib.parse
import urllib.request

import pytest
import streamlit as st
import yaml
from streamlit.testing.v1 import AppTest

from ceva_helper import draft
from ceva_helper.commands import check_setup, measure_speed
from ceva_helper.core import settings

APPS = settings.PACKAGE_DIR / "apps"
EIGHT = "mistralai/Ministral-3-8B-Instruct-2512"
FOURTEEN = "mistralai/Ministral-3-14B-Instruct-2512"
URL8 = "http://ceva-vllm-8b:8000"
URL14 = "http://ceva-vllm-14b:8000"
SERVERS = ((EIGHT, URL8), (FOURTEEN, URL14))
SENTENCE = "Could you please check if the items are still in the warehouse?"
EMAIL = "Locatie: BFC\nEAN: ITEM000000001\nGraag het artikel opnieuw meten.\n"


class Calls(list):
    """The calls the fake servers got; .down holds the addresses that do not answer."""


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
    """The stack's settings: two vLLM services, both trusted, the 14B as the draft model."""
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(settings, "DRAFT_MODEL", FOURTEEN)
    monkeypatch.setattr(settings, "VLLM_SERVERS", SERVERS)
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ("ceva-vllm-8b", "ceva-vllm-14b"))


# ---------------------------------------------------------------- the setting
def test_by_default_there_is_one_server_and_no_list():
    assert settings.VLLM_SERVERS == ()  # conftest removed CEVA_VLLM_SERVERS
    assert settings.vllm_servers() == ((settings.DRAFT_MODEL, settings.VLLM_URL),)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ()),
        ("   ", ()),
        (f"{EIGHT}@{URL8}", ((EIGHT, URL8),)),
        (f"{EIGHT}@{URL8}/,{FOURTEEN}@{URL14}", SERVERS),
        (f" {EIGHT}@{URL8} {FOURTEEN}@{URL14},, ", SERVERS),
        ("Qwen/Qwen3-8B@https://ceva-vllm:8443", (("Qwen/Qwen3-8B", "https://ceva-vllm:8443"),)),
    ],
)
def test_the_servers_are_model_at_address_pairs(text, expected):
    assert settings._vllm_servers(text) == expected  # noqa: SLF001


@pytest.mark.parametrize(
    "text",
    [
        EIGHT,  # no address
        f"{EIGHT}@",
        f"@{URL8}",
        f"{EIGHT}@ceva-vllm-8b:8000",  # no http://
        f"{EIGHT}@ftp://ceva-vllm-8b",
        f"{EIGHT}@{URL8},{EIGHT}@{URL14}",  # the same model twice
    ],
)
def test_a_wrong_pair_stops_the_start(text):
    with pytest.raises(SystemExit, match="CEVA_VLLM_SERVERS"):
        settings._vllm_servers(text)  # noqa: SLF001


def test_each_server_gets_a_button_with_a_friendly_label(monkeypatch):
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(settings, "VLLM_SERVERS", SERVERS)
    assert settings.draft_buttons() == (("Ministral 3 8B", EIGHT), ("Ministral 3 14B", FOURTEEN))
    monkeypatch.setattr(settings, "VLLM_SERVERS", (("Qwen/Qwen3-8B-AWQ", URL8),))
    assert settings.draft_buttons() == (("Qwen3-8B-AWQ", "Qwen/Qwen3-8B-AWQ"),)
    assert not settings.one_model_at_a_time()
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "ollama")
    assert settings.one_model_at_a_time()


def test_a_model_goes_to_its_own_server(monkeypatch):
    monkeypatch.setattr(settings, "VLLM_SERVERS", SERVERS)
    assert settings.vllm_url_for(EIGHT) == URL8
    assert settings.vllm_url_for(FOURTEEN) == URL14
    assert settings.vllm_url_for("another/model") == settings.VLLM_URL
    assert (
        settings.vllm_url_for("another/model", default="http://127.0.0.1:1") == "http://127.0.0.1:1"
    )


# ---------------------------------------------------------------- the privacy guard checks every address
def test_the_guard_accepts_both_services_and_refuses_one_that_is_not_trusted(monkeypatch, platform):
    settings.local_ollama_only()
    assert settings.draft_server_problem() is None
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ("ceva-vllm-8b",))  # the 14B is not trusted
    with pytest.raises(SystemExit, match=f"CEVA_VLLM_SERVERS is {URL14}, which is not this laptop"):
        settings.local_ollama_only()
    assert settings.draft_server_problem() == "CEVA_VLLM_SERVERS is not this laptop, so no draft"


def test_one_far_address_among_good_ones_stops_the_draft(monkeypatch, platform):
    monkeypatch.setattr(
        settings, "VLLM_SERVERS", ((EIGHT, URL8), (FOURTEEN, "http://evil.example:8000"))
    )
    with pytest.raises(SystemExit, match="http://evil.example:8000, which is not this laptop"):
        settings.local_ollama_only()
    assert settings.draft_server_problem() == "CEVA_VLLM_SERVERS is not this laptop, so no draft"


def test_the_trusted_names_still_never_work_for_ollama(monkeypatch, platform):
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://ceva-vllm-8b:11434")
    with pytest.raises(SystemExit, match="OLLAMA_URL is http://ceva-vllm-8b:11434"):
        settings.local_ollama_only()


def test_the_speed_test_and_the_set_up_check_follow_the_same_rules(monkeypatch, platform):
    monkeypatch.setattr(measure_speed, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(measure_speed, "VLLM_SERVERS", SERVERS)
    monkeypatch.setattr(measure_speed, "VLLM_TRUSTED_HOSTS", ("ceva-vllm-8b", "ceva-vllm-14b"))
    measure_speed.stay_local()
    monkeypatch.setattr(measure_speed, "VLLM_TRUSTED_HOSTS", ("ceva-vllm-8b",))
    with pytest.raises(SystemExit, match="not this laptop"):
        measure_speed.stay_local()

    asked = []

    class Opener:
        def open(self, url, timeout=0):
            asked.append(url)
            model = EIGHT if "8b" in url else FOURTEEN
            return FakeResponse(json.dumps({"data": [{"id": model}]}).encode())

    monkeypatch.setattr(check_setup.urllib.request, "build_opener", lambda *handlers: Opener())
    monkeypatch.setattr(check_setup, "VLLM_SERVERS", SERVERS)
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ("ceva-vllm-8b",))
    assert check_setup.vllm_models() == [EIGHT]  # the 14B is not trusted here: never asked
    assert asked == [f"{URL8}/v1/models"]
    monkeypatch.setattr(settings, "VLLM_TRUSTED_HOSTS", ("ceva-vllm-8b", "ceva-vllm-14b"))
    asked.clear()
    assert check_setup.vllm_models() == [EIGHT, FOURTEEN]
    assert asked == [f"{URL8}/v1/models", f"{URL14}/v1/models"]


# ---------------------------------------------------------------- the requests
@pytest.fixture
def servers(monkeypatch, platform):
    """Two fake vLLM servers. Returns the list of (address, model asked, body) of every call."""
    calls = Calls()
    down = calls.down = set()

    def fake_urlopen(request, timeout=0):
        url = request if isinstance(request, str) else request.full_url
        base = url.rsplit("/v1/", 1)[0]
        if base in down:
            raise OSError("connection refused")
        if url.endswith("/v1/models"):
            model = EIGHT if base == URL8 else FOURTEEN
            return FakeResponse(json.dumps({"data": [{"id": model}]}).encode())
        if url.endswith("/v1/chat/completions"):
            body = json.loads(request.data)
            calls.append((base, body["model"], body))
            message = {"role": "assistant", "content": json.dumps({"english": SENTENCE})}
            answer = {"choices": [{"message": message, "finish_reason": "stop"}], "usage": {}}
            return FakeResponse(json.dumps(answer).encode())
        raise OSError("not part of this test")  # for example the meaning model

    monkeypatch.setattr(draft, "BACKEND", "vllm")
    monkeypatch.setattr(draft, "VLLM_URL", "http://127.0.0.1:8000")
    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    return calls


def test_each_model_asks_its_own_server_and_ministral_gets_no_thinking_flag(servers):
    for model in (EIGHT, FOURTEEN):
        out = draft.first_message(EMAIL, None, model=model, examples=[])
        assert out["draft"], out
    assert [(base, model) for base, model, _body in servers] == [(URL8, EIGHT), (URL14, FOURTEEN)]
    assert all("chat_template_kwargs" not in body for _b, _m, body in servers)  # only Qwen3 thinks


def test_qwen3_still_gets_the_no_thinking_flag(servers, monkeypatch):
    monkeypatch.setattr(settings, "VLLM_SERVERS", (("Qwen/Qwen3-8B-AWQ", URL8),))
    draft.first_message(EMAIL, None, model="Qwen/Qwen3-8B-AWQ", examples=[])
    [(_base, _model, body)] = servers
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_a_button_is_ready_when_its_own_server_serves_its_model(servers):
    assert draft.draft_ready(EIGHT) and draft.draft_ready(FOURTEEN)
    servers.down.add(URL14)
    assert draft.draft_ready(EIGHT)
    assert not draft.draft_ready(FOURTEEN)
    assert not draft.draft_ready("another/model")  # not served anywhere


# ---------------------------------------------------------------- the page
def open_page():
    """The agent card, the fake tickets read, on the page with the draft."""
    at = AppTest.from_file(str(APPS / "agent_card.py"), default_timeout=120).run()
    at.sidebar.checkbox(key="live_fake").check().run()
    [read] = [b for b in at.sidebar.button if b.label == "Read the tickets"]
    at = read.click().run()
    return at.sidebar.radio[0].set_value("TOPdesk view (simulated)").run()


def buttons(at):
    """The draft buttons by label."""
    return {b.label: b for b in at.button if b.label.startswith("Write the draft with")}


def test_the_page_has_one_button_per_server_and_each_asks_its_own(
    servers, keep_process_state, monkeypatch
):
    monkeypatch.setenv("CEVA_APP_REHEARSAL", "1")
    st.cache_resource.clear()
    try:
        at = open_page()
        assert not at.exception, [e.value for e in at.exception]
        shown = buttons(at)
        assert sorted(shown) == [
            "Write the draft with Ministral 3 14B",
            "Write the draft with Ministral 3 8B",
        ]
        assert not any(b.disabled for b in shown.values())
        assert not [c for c in at.caption if "one model sits in memory" in c.value]  # two servers
        at = shown["Write the draft with Ministral 3 8B"].click().run()
        at = buttons(at)["Write the draft with Ministral 3 14B"].click().run()
        assert not at.exception, [e.value for e in at.exception]
        assert [(base, model) for base, model, _ in servers] == [(URL8, EIGHT), (URL14, FOURTEEN)]
        labels = [t.label for t in at.text_area if t.label.startswith("Draft by")]
        assert [label.split(" (")[0] for label in labels] == [
            "Draft by Ministral 3 8B",
            "Draft by Ministral 3 14B",
        ]
    finally:
        st.cache_resource.clear()


def test_a_service_that_is_not_up_only_switches_its_button_off(
    servers, keep_process_state, monkeypatch
):
    monkeypatch.setenv("CEVA_APP_REHEARSAL", "1")
    servers.down.add(URL14)
    st.cache_resource.clear()
    try:
        at = open_page()
        assert not at.exception, [e.value for e in at.exception]
        shown = buttons(at)
        assert not shown["Write the draft with Ministral 3 8B"].disabled
        assert shown["Write the draft with Ministral 3 14B"].disabled
        assert any("not served by vLLM yet" in c.value for c in at.caption)
        at = shown["Write the draft with Ministral 3 8B"].click().run()
        assert [t for t in at.text_area if t.label.startswith("Draft by Ministral 3 8B")]
    finally:
        st.cache_resource.clear()


# ---------------------------------------------------------------- the stack file agrees with the settings
def stack():
    """The services of docker-compose.yml."""
    return yaml.safe_load(
        (settings.PROJECT_DIR / "docker-compose.yml").read_text(encoding="utf-8")
    )["services"]


def test_the_stack_file_and_the_settings_agree():
    services = stack()
    env = services["ceva-app"]["environment"]
    assert env["CEVA_DRAFT_BACKEND"] == "vllm"
    pairs = settings._vllm_servers(env["CEVA_VLLM_SERVERS"])  # noqa: SLF001  (the same parser as the app)
    trusted = settings._trusted_hosts(env["CEVA_VLLM_TRUSTED_HOSTS"])  # noqa: SLF001
    assert [m for m, _ in pairs] == [EIGHT, FOURTEEN]
    assert env["CEVA_DRAFT_MODEL"] in [
        m for m, _ in pairs
    ]  # the TOPdesk page asks a model it can reach
    assert "CEVA_OLLAMA_MODEL" not in env
    for model, address in pairs:
        host = urllib.parse.urlsplit(address).hostname
        assert host in trusted, f"{host} is not in CEVA_VLLM_TRUSTED_HOSTS"
        service = services[host]  # the host name is the name of a service of this stack
        assert service["image"].startswith("vllm/vllm-openai:")
        assert service["command"][service["command"].index("--model") + 1] == model
        assert "ports" not in service  # nothing outside the platform can reach it
        assert "BUAS_GPU_MEMORY" in service["environment"]
        assert any(v.endswith(":/root/.cache/huggingface") for v in service["volumes"])
    assert set(trusted) == {
        urllib.parse.urlsplit(a).hostname for _m, a in pairs
    }  # nothing extra trusted
