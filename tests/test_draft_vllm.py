"""Tests of the vLLM backend of the draft (decision 0008): the setting, the local-only guard, the request.

Covers core/settings.py (CEVA_DRAFT_BACKEND, VLLM_URL, draft_server, local_ollama_only), draft.py (the
request sent to /v1/chat/completions, the answer read back, vllm_ready and draft_ready) and
commands/check_setup.py (the vLLM lines). Made-up emails only. No vLLM and no Ollama: every call is
replaced by a small fake that keeps what the helper would have sent.
"""

import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

from ceva_helper import draft
from ceva_helper.commands import check_setup
from ceva_helper.core import settings

MINISTRAL = "hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M"
QWEN3_8B = "Qwen/Qwen3-8B"
EMAIL = (
    "Locatie: BFC\n"
    "EAN: ITEM000000001\n"
    "Graag het artikel opnieuw meten. De maten 30x20x10 cm kloppen niet.\n"
)
DRAFT = (
    "Hi,\n\nCould you please re-measure the item at BFC?\n\n"
    "Locatie: BFC\nEAN: ITEM000000001\n\nThanks"
)
SENTENCE = "Could you please re-measure the item at <<SITE_A>>?"


class FakeResponse(io.BytesIO):
    """A urlopen() answer with the context manager the code uses."""

    def __enter__(self):
        """Enter the with block."""
        return self

    def __exit__(self, *exc):
        """Leave the with block."""
        return False


def chat_answer(content=None, finish="stop", **extra):
    """A made-up vLLM /v1/chat/completions answer."""
    message = {"role": "assistant", "content": json.dumps({"english": SENTENCE})}
    if content is not None:
        message["content"] = content
    message.update(extra)
    return {
        "choices": [{"message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 321, "completion_tokens": 17},
    }


@pytest.fixture
def vllm(monkeypatch):
    """Make the draft use vLLM and replace the call to it. Returns the sent requests and the answer."""
    monkeypatch.setattr(draft, "BACKEND", "vllm")
    sent = []
    reply = {"answer": chat_answer()}

    def fake_urlopen(request, timeout=0):
        sent.append(request)
        if isinstance(reply["answer"], Exception):
            raise reply["answer"]
        return FakeResponse(json.dumps(reply["answer"]).encode())

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    return sent, reply


def run_settings(tmp_path, **env):
    """Import the settings in a fresh process with these environment variables; returns the process."""
    code = (
        "from ceva_helper.core import settings\n"
        "from ceva_helper import draft\n"
        "print(settings.DRAFT_BACKEND, settings.DRAFT_MODEL, settings.VLLM_URL,\n"
        "      draft.BACKEND, draft.MODEL)\n"
    )
    full = dict(
        os.environ,
        CEVA_DATA_DIR=str(tmp_path / "data"),
        OLLAMA_URL="http://127.0.0.1:9",
        PYTHONDONTWRITEBYTECODE="1",
    )
    for name in ("CEVA_DRAFT_BACKEND", "CEVA_DRAFT_MODEL", "VLLM_URL"):
        full.pop(name, None)
    full.update(env)
    return subprocess.run(  # noqa: S603  (our own interpreter and our own code)
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=full,
        capture_output=True,
        text=True,
        timeout=120,
    )


# ---------------------------------------------------------------- the settings
def test_without_settings_nothing_changes():
    assert settings.DRAFT_BACKEND == "ollama" and draft.BACKEND == "ollama"
    assert settings.DRAFT_MODEL == MINISTRAL  # the default is not changed (decision 0006 point 3)
    assert settings.VLLM_URL == "http://127.0.0.1:8000"
    assert settings.QWEN3_8B_DRAFT_MODEL == "hf.co/Qwen/Qwen3-8B-GGUF:Q4_K_M"
    assert settings.DEFAULT_VLLM_DRAFT_MODEL == QWEN3_8B  # the model id of recipes.vllm.ai
    assert settings.VLLM_QWEN3_8B_AWQ_MODEL == "Qwen/Qwen3-8B-AWQ"


def test_the_backend_and_the_vllm_address_are_settings(tmp_path):
    cases = [
        ({}, "ollama", MINISTRAL, "http://127.0.0.1:8000"),
        ({"CEVA_DRAFT_BACKEND": " VLLM "}, "vllm", QWEN3_8B, "http://127.0.0.1:8000"),
        ({"CEVA_DRAFT_BACKEND": ""}, "ollama", MINISTRAL, "http://127.0.0.1:8000"),
        (
            {"CEVA_DRAFT_BACKEND": "vllm", "CEVA_DRAFT_MODEL": "Qwen/Qwen3-8B-AWQ"},
            "vllm",
            "Qwen/Qwen3-8B-AWQ",
            "http://127.0.0.1:8000",
        ),
        (
            {
                "CEVA_DRAFT_BACKEND": "vllm",
                "VLLM_URL": "http://localhost:8123",
                "CEVA_DRAFT_MODEL": " ",
            },
            "vllm",
            QWEN3_8B,  # only spaces: the default of the backend
            "http://localhost:8123",
        ),
        (
            {"CEVA_DRAFT_MODEL": "made-up-model:1b"},  # an Ollama tag keeps working as before
            "ollama",
            "made-up-model:1b",
            "http://127.0.0.1:8000",
        ),
    ]
    for env, backend, model, url in cases:
        done = run_settings(tmp_path, **env)
        assert done.returncode == 0, done.stderr[-500:]
        assert done.stdout.split() == [backend, model, url, backend, model], env
    assert list(tmp_path.iterdir()) == []  # nothing was made


def test_an_unknown_backend_stops_with_a_clear_message(tmp_path):
    done = run_settings(tmp_path, CEVA_DRAFT_BACKEND="triton")
    assert done.returncode != 0
    assert "CEVA_DRAFT_BACKEND is 'triton'" in done.stderr
    assert "ollama, vllm" in done.stderr


# ---------------------------------------------------------------- the email text stays on this laptop
@pytest.fixture
def default_opener(monkeypatch):
    """The guard installs a no-proxy opener; pytest puts urllib's own back after the test."""
    monkeypatch.setattr(urllib.request, "_opener", None)


def test_draft_server_is_the_one_that_writes_the_draft(monkeypatch):
    assert settings.draft_server() == ("OLLAMA_URL", settings.OLLAMA_URL)
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(settings, "VLLM_URL", "http://127.0.0.1:8000")
    assert settings.draft_server() == ("VLLM_URL", "http://127.0.0.1:8000")


def test_the_guard_refuses_a_vllm_on_another_computer(monkeypatch, default_opener):
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    for url in ("http://10.1.2.3:8000", "http://made-up.example:8000"):
        monkeypatch.setattr(settings, "VLLM_URL", url)
        with pytest.raises(SystemExit, match=f"VLLM_URL is {url}, which is not this laptop"):
            settings.local_ollama_only()
    assert urllib.request._opener is None  # stopped before the opener was installed
    for url in ("http://127.0.0.1:8000", "http://localhost:8000", "http://[::1]:8000"):
        monkeypatch.setattr(settings, "VLLM_URL", url)
        settings.local_ollama_only()  # this laptop is fine
    handlers = urllib.request._opener.handlers  # noqa: SLF001  (the opener urlopen uses now)
    assert not [h for h in handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies]


def test_the_guard_still_checks_ollama_first_and_ignores_vllm_when_it_is_not_used(
    monkeypatch, default_opener
):
    monkeypatch.setattr(settings, "VLLM_URL", "http://10.1.2.3:8000")
    settings.local_ollama_only()  # backend ollama: a far VLLM_URL is never contacted, so no stop
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://10.9.9.9:11434")
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    with pytest.raises(SystemExit, match="OLLAMA_URL is http://10.9.9.9:11434"):
        settings.local_ollama_only()  # the meaning model still goes to Ollama
    with pytest.raises(SystemExit, match="not this laptop"):
        settings.local_ollama_only("http://10.1.2.3:11434")  # an address given is the one checked


# ---------------------------------------------------------------- the request to vLLM
def test_the_vllm_request(vllm):
    sent, _reply = vllm
    out = draft.first_message(EMAIL, None, model=QWEN3_8B, examples=[])
    assert len(sent) == 1
    request = sent[0]
    assert request.full_url == "http://127.0.0.1:8000/v1/chat/completions"
    assert request.get_header("Content-type") == "application/json"
    body = json.loads(request.data)
    assert sorted(body) == [
        "chat_template_kwargs",
        "max_tokens",
        "messages",
        "model",
        "response_format",
        "seed",
        "stream",
        "temperature",
    ]  # nothing of Ollama's request: no think, format or options
    assert body["model"] == QWEN3_8B and body["stream"] is False
    assert body["chat_template_kwargs"] == {"enable_thinking": False}  # Qwen3 thinks by default
    assert (body["temperature"], body["seed"], body["max_tokens"]) == (0, 42, 300)
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "draft",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {"english": {"type": "string"}},
                "required": ["english"],
            },
        },
    }
    # the same messages as for Ollama: the system prompt, then the email with its values hidden
    assert body["messages"][0] == {
        "role": "system",
        "content": draft.SYSTEM.format(task=draft.TASK_ASK),
    }
    assert body["messages"][-1]["role"] == "user"
    assert "<<SITE_A>>" in body["messages"][-1]["content"]
    assert "BFC" not in body["messages"][-1]["content"]  # the values never go to the model
    assert out["draft"] == DRAFT and out["model"] == QWEN3_8B
    assert out["problems"] == []


def test_ollama_options_are_mapped_or_left_out(vllm):
    sent, _reply = vllm
    draft.first_message(
        EMAIL, None, examples=[], options={"num_gpu": 0, "num_ctx": 4096, "num_predict": 120}
    )
    body = json.loads(sent[0].data)
    assert body["max_tokens"] == 120  # num_predict
    for ollama_only in ("num_gpu", "num_ctx", "options"):
        assert ollama_only not in body


def test_the_vllm_address_can_have_a_slash_at_the_end(vllm, monkeypatch):
    sent, _reply = vllm
    monkeypatch.setattr(draft, "VLLM_URL", "http://127.0.0.1:8123/")
    draft.first_message(EMAIL, None, examples=[])
    assert sent[0].full_url == "http://127.0.0.1:8123/v1/chat/completions"


def test_the_kind_first_test_works_on_vllm_too(vllm):
    sent, reply = vllm
    reply["answer"] = chat_answer(json.dumps({"kind": "measure", "english": SENTENCE}))
    out = draft.first_message(EMAIL, None, examples=[], kind_mode=True, hint="measure")
    schema = json.loads(sent[0].data)["response_format"]["json_schema"]["schema"]
    assert schema["required"] == ["kind", "english"]
    assert schema["properties"]["kind"]["enum"] == list(draft.KIND_CHOICES)
    assert out["kind"] == "measure" and out["draft"] == DRAFT


# ---------------------------------------------------------------- the answer from vLLM
def test_the_counts_are_read_like_the_ollama_ones(vllm):
    _sent, reply = vllm
    reply["answer"] = chat_answer(reasoning_content="some thoughts")
    counts = {}
    sentence = draft._ask_model("system", [], "user", model=QWEN3_8B, details=counts)  # noqa: SLF001
    assert sentence == SENTENCE
    assert counts == {
        "done_reason": "stop",
        "eval_count": 17,
        "prompt_eval_count": 321,
        "content_chars": len(json.dumps({"english": SENTENCE})),
        "thinking_chars": len("some thoughts"),
    }


def test_a_think_block_is_cut_out_of_the_answer(vllm):
    _sent, reply = vllm
    reply["answer"] = chat_answer(
        "<think>\nThe email asks to measure.\n</think>\n\n" + json.dumps({"english": SENTENCE})
    )
    out = draft.first_message(EMAIL, None, examples=[])
    assert out["draft"] == DRAFT and out["problems"] == []


def test_an_answer_cut_off_at_the_token_limit_gives_no_draft(vllm):
    _sent, reply = vllm
    reply["answer"] = chat_answer('{"english": "Could you please re-meas', finish="length")
    out = draft.first_message(EMAIL, None, examples=[])
    assert out["draft"] is None
    assert out["problems"] == ["the model's answer was cut off"]
    assert out["answer_counts"]["done_reason"] == "length"  # the cut-off accounting still works
    assert out["answer_counts"]["eval_count"] == 17


@pytest.mark.parametrize(
    "answer",
    [
        {"choices": [], "usage": {}},  # no choice at all
        chat_answer(content=""),  # an empty answer (for example only thinking)
        {"choices": [{"message": {"content": None}, "finish_reason": "length"}]},
        chat_answer('{"kind": "measure"}'),  # JSON without the english field
    ],
)
def test_an_unreadable_answer_gives_no_draft_and_no_crash(vllm, answer):
    _sent, reply = vllm
    reply["answer"] = answer
    out = draft.first_message(EMAIL, None, examples=[])
    assert out["draft"] is None
    assert out["problems"] == ["the model's answer was cut off"]


def test_the_safety_check_is_the_same_on_vllm(vllm):
    _sent, reply = vllm
    reply["answer"] = chat_answer(json.dumps({"english": "Please count the <<COUNT_Z>> items."}))
    out = draft.first_message(EMAIL, None, examples=[])
    assert out["draft"] is None
    assert out["problems"] == ["markers the model made up: ['<<COUNT_Z>>']"]


def test_vllm_that_does_not_answer_gives_no_draft_and_no_crash(vllm):
    _sent, reply = vllm
    reply["answer"] = urllib.error.URLError("connection refused")
    out = draft.first_message(EMAIL, None, examples=[])
    assert out["draft"] is None
    assert out["problems"] == ["the model did not answer (<urlopen error connection refused>)"]
    reply["answer"] = urllib.error.HTTPError(
        "http://127.0.0.1:8000", 404, "model not found", None, io.BytesIO(b"{}")
    )
    out = draft.first_message(EMAIL, None, examples=[])
    assert out["problems"] == ["the model did not answer (404)"]


# ---------------------------------------------------------------- is the server there?
def models_answer(*ids):
    """A made-up /v1/models answer."""
    return FakeResponse(json.dumps({"data": [{"id": i, "object": "model"} for i in ids]}).encode())


def test_vllm_ready_asks_v1_models_and_compares_the_model_id(monkeypatch):
    seen = []

    def fake_urlopen(url, timeout=0):
        seen.append(url)
        return models_answer("Qwen/Qwen3-8B-AWQ")

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    assert draft.vllm_ready("Qwen/Qwen3-8B-AWQ") is True
    assert draft.vllm_ready(QWEN3_8B) is False  # another model than the one served
    assert seen == ["http://127.0.0.1:8000/v1/models"] * 2

    def refused(url, timeout=0):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(draft.urllib.request, "urlopen", refused)
    assert draft.vllm_ready(QWEN3_8B) is False


def test_draft_ready_asks_the_server_of_the_backend(monkeypatch):
    seen = []

    def fake_urlopen(url, timeout=0):
        seen.append(url)
        if url.endswith("/v1/models"):
            return models_answer("m")
        return FakeResponse(json.dumps({"models": [{"name": "m"}]}).encode())

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    assert draft.draft_ready("m") is True
    assert seen[-1].endswith("/api/tags")  # ollama: unchanged
    monkeypatch.setattr(draft, "BACKEND", "vllm")
    assert draft.draft_ready("m") is True
    assert seen[-1].endswith("/v1/models")


# ---------------------------------------------------------------- ceva-check-setup
def test_the_set_up_check_shows_the_vllm_lines(monkeypatch, capsys):
    monkeypatch.setattr(check_setup, "git", lambda *args: None)
    monkeypatch.setattr(check_setup, "load_supplier_names", lambda: (None, "made-up note"))
    monkeypatch.setattr(check_setup, "ollama_models", lambda: ["bge-m3:latest"])
    monkeypatch.setattr(check_setup, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(check_setup, "DRAFT_MODEL", QWEN3_8B)
    monkeypatch.setattr(check_setup, "vllm_models", lambda: [QWEN3_8B])
    assert check_setup.main([]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "  draft backend        : vllm" in lines
    assert "  VLLM_URL             : http://127.0.0.1:8000" in lines
    assert "  vLLM draft model     : yes" in lines
    assert not [line for line in lines if line.startswith("  Ollama draft model")]
    monkeypatch.setattr(check_setup, "vllm_models", lambda: None)
    check_setup.main([])
    assert "  vLLM                 : not answering (needed for the draft)" in (
        capsys.readouterr().out.splitlines()
    )


def test_the_set_up_check_for_ollama_keeps_its_lines(monkeypatch, capsys):
    monkeypatch.setattr(check_setup, "git", lambda *args: None)
    monkeypatch.setattr(check_setup, "load_supplier_names", lambda: (None, "made-up note"))
    monkeypatch.setattr(check_setup, "ollama_models", lambda: [MINISTRAL])
    monkeypatch.setattr(check_setup, "DRAFT_MODEL", MINISTRAL)
    check_setup.main([])
    lines = capsys.readouterr().out.splitlines()
    assert "  draft backend        : ollama" in lines
    assert "  Ollama draft model   : yes" in lines
    assert not [line for line in lines if "VLLM_URL" in line or "vLLM" in line]


def test_vllm_models_reads_v1_models_and_only_on_this_laptop(monkeypatch):
    class Opener:
        def open(self, url, timeout=0):
            assert url == "http://127.0.0.1:8000/v1/models"
            return models_answer("a", "b")

    monkeypatch.setattr(check_setup.urllib.request, "build_opener", lambda *handlers: Opener())
    assert check_setup.vllm_models() == ["a", "b"]
    monkeypatch.setattr(check_setup, "VLLM_URL", "http://10.1.2.3:8000")
    assert check_setup.vllm_models() is None  # another computer: never asked


# ---------------------------------------------------------------- the other places that guard the address
def test_the_page_draft_stops_on_a_vllm_on_another_computer(monkeypatch):
    assert settings.draft_server_problem() is None  # ollama on 127.0.0.1:9 (conftest): this laptop
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://10.1.2.3:11434")
    assert settings.draft_server_problem() == "OLLAMA_URL is not this laptop, so no draft"
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(settings, "VLLM_URL", "http://127.0.0.1:8000")
    assert (
        settings.draft_server_problem() is None
    )  # vLLM is the draft server: Ollama's address is not asked
    for url in (
        "http://10.1.2.3:8000",
        "http://127.0.0.1.example.com:8000",
        "http://127.0.0.1@evil.example:8000",
    ):
        monkeypatch.setattr(settings, "VLLM_URL", url)
        assert settings.draft_server_problem() == "VLLM_URL is not this laptop, so no draft", url


def test_the_speed_test_stops_on_a_vllm_on_another_computer(monkeypatch, default_opener):
    from ceva_helper.commands import measure_speed

    measure_speed.stay_local()  # ollama on this laptop: fine
    monkeypatch.setattr(measure_speed, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(measure_speed, "VLLM_URL", "http://10.1.2.3:8000")
    with pytest.raises(
        SystemExit, match="VLLM_URL is http://10.1.2.3:8000, which is not this laptop"
    ):
        measure_speed.stay_local()
    monkeypatch.setattr(measure_speed, "VLLM_URL", "http://127.0.0.1:8000")
    measure_speed.stay_local()


# ---------------------------------------------------------------- how long the draft waits for the model
def test_the_draft_timeout_is_a_setting_with_180_seconds_as_default(tmp_path):
    assert settings.DRAFT_TIMEOUT == 180  # conftest removed CEVA_DRAFT_TIMEOUT
    for text, expected in [
        ("", 180),
        ("900", 900.0),
        (" 45 ", 45.0),
        ("abc", 180),
        ("0", 180),
        ("-5", 180),
        ("inf", 180),  # a socket cannot wait for ever: inf raises OverflowError
        ("nan", 180),
        ("1e300", 86400.0),  # at most one day
    ]:
        assert settings._timeout_seconds(text) == expected, text  # noqa: SLF001


@pytest.mark.parametrize("backend", ["ollama", "vllm"])
def test_both_backends_wait_as_long_as_the_setting_says(monkeypatch, backend):
    waited = []

    def fake_urlopen(request, timeout=0):
        waited.append(timeout)
        body = {"message": {"content": json.dumps({"english": SENTENCE})}}
        if backend == "vllm":
            body = chat_answer()
        return FakeResponse(json.dumps(body).encode())

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(draft, "BACKEND", backend)
    draft.first_message(EMAIL, None, examples=[])
    monkeypatch.setattr(draft, "DRAFT_TIMEOUT", 900.0)
    draft.first_message(EMAIL, None, examples=[])
    assert waited == [180, 900.0]


def test_a_dropped_connection_gives_no_draft_and_no_crash(vllm):
    import http.client

    _sent, reply = vllm
    for error in (http.client.RemoteDisconnected("closed"), ConnectionResetError("reset")):
        reply["answer"] = error
        out = draft.first_message(EMAIL, None, examples=[])
        assert out["draft"] is None
        assert out["problems"] and out["problems"][0].startswith("the model did not answer")
