"""Tests of the draft model setting and the kind-first test mode of the draft.

Covers core/settings.py (CEVA_DRAFT_MODEL), draft.py (the request it sends, with the kind-first
mode off and on) and commands/check_setup.py (the draft model line). Made-up emails only. No
Ollama: every call is replaced by a small fake that keeps what the helper would have sent.
"""

import hashlib
import io
import json
import os
import subprocess
import sys

import pytest

from ceva_helper import draft
from ceva_helper.commands import check_setup
from ceva_helper.core import settings

QWEN = (
    "hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M"  # the old default: the pinned requests below
)
MINISTRAL = "hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M"  # the default now
EMAIL = (
    "Locatie: BFC\n"
    "EAN: ITEM000000001\n"
    "Graag het artikel opnieuw meten. De maten 30x20x10 cm kloppen niet.\n"
)
EXAMPLES = [
    (
        "Subcategory: Hermetingsverzoek\nEmail (values hidden):\nGraag meten.",
        json.dumps({"english": "Could you re-measure the item?"}),
    )
]
# SHA-256 of the exact bytes first_message() sent to Ollama for EMAIL, measured on the code before
# the kind-first mode came in (the 26 Nov package, code files 1c303a68d230). With kind mode off the
# request must stay byte for byte the same.
OLD_REQUEST_WITH_EXAMPLES = "3288093939a4a5dae7d4d2fa8d5b40be06794875513d29b63bd682b96db6536f"
OLD_REQUEST_WITHOUT_EXAMPLES = "75239f14e7c597084fb4661f513f407108128c783dc2127e937201d69f64477e"
OLD_KEYS = ["draft", "examples", "model", "problems", "question", "raw", "seconds"]
DRAFT = (
    "Hi,\n\nCould you please re-measure the item at BFC?\n\n"
    "Locatie: BFC\nEAN: ITEM000000001\n\nThanks"
)
HINT = "measure (re-measure the item)"


class FakeResponse(io.BytesIO):
    """A urlopen() answer with the context manager the code uses."""

    def __enter__(self):
        """Enter the with block."""
        return self

    def __exit__(self, *exc):
        """Leave the with block."""
        return False


@pytest.fixture
def fake_ollama(monkeypatch):
    """Replace the call to Ollama. Returns the sent bodies and the answer, which a test may change."""
    sent = []
    reply = {"english": "Could you please re-measure the item at <<SITE_A>>?"}

    def fake_urlopen(request, timeout=0):
        sent.append(request.data)
        content = json.dumps(reply)
        return FakeResponse(json.dumps({"message": {"content": content}}).encode())

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    return sent, reply


# ---------------------------------------------------------------- CEVA_DRAFT_MODEL
def test_the_draft_model_is_one_setting_with_the_ministral_default():
    assert settings.DEFAULT_DRAFT_MODEL == MINISTRAL
    assert settings.QWEN_DRAFT_MODEL == QWEN  # kept for the benchmark rows
    assert settings.DRAFT_MODEL == MINISTRAL  # conftest.py removed CEVA_DRAFT_MODEL
    assert draft.MODEL == settings.DRAFT_MODEL
    assert check_setup.DRAFT_MODEL == settings.DRAFT_MODEL


def test_ceva_draft_model_sets_the_draft_and_the_set_up_check(tmp_path):
    code = (
        "from ceva_helper.core import settings\n"
        "from ceva_helper import draft\n"
        "from ceva_helper.commands import check_setup\n"
        "print(settings.DRAFT_MODEL, draft.MODEL, check_setup.DRAFT_MODEL,\n"
        "      draft.first_message.__defaults__[2], draft.ollama_ready.__defaults__[0])\n"
    )
    cases = [("made-up-model:1b", "made-up-model:1b"), (" made-up-model:1b ", "made-up-model:1b")]
    cases += [("", MINISTRAL), ("   ", MINISTRAL)]
    for value, expected in cases:
        env = dict(
            os.environ,
            CEVA_DRAFT_MODEL=value,  # an empty value (or only spaces) means the default
            CEVA_DATA_DIR=str(tmp_path / "data"),
            OLLAMA_URL="http://127.0.0.1:9",
            PYTHONDONTWRITEBYTECODE="1",
        )
        done = subprocess.run(  # noqa: S603  (our own interpreter and our own code)
            [sys.executable, "-c", code],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert done.returncode == 0, done.stderr[-500:]
        assert done.stdout.split() == [expected] * 5
    assert list(tmp_path.iterdir()) == []  # nothing was made


def test_the_set_up_check_prints_the_draft_model(monkeypatch, capsys):
    # no git, no supplier list and a made-up Ollama answer, so the check reads nothing of ours
    monkeypatch.setattr(check_setup, "git", lambda *args: None)
    monkeypatch.setattr(check_setup, "load_supplier_names", lambda: (None, "made-up note"))
    monkeypatch.setattr(check_setup, "ollama_models", lambda: ["made-up-model:1b"])
    monkeypatch.setattr(check_setup, "DRAFT_MODEL", "made-up-model:1b")
    assert check_setup.main([]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "  draft model          : made-up-model:1b" in lines
    assert "  Ollama draft model   : yes" in lines


# ---------------------------------------------------------------- kind-first mode off: nothing changes
def test_kind_mode_off_sends_exactly_the_old_request(fake_ollama):
    sent, _reply = fake_ollama
    # the hashes were made with the Qwen request, so the model is named here
    with_examples = draft.first_message(EMAIL, "Hermetingsverzoek", model=QWEN, examples=EXAMPLES)
    without = draft.first_message(EMAIL, None, model=QWEN, examples=[])
    # a hint without kind mode changes nothing either
    hinted = draft.first_message(
        EMAIL, "Hermetingsverzoek", model=QWEN, examples=EXAMPLES, kind_mode=False, hint=HINT
    )
    assert [hashlib.sha256(data).hexdigest() for data in sent] == [
        OLD_REQUEST_WITH_EXAMPLES,
        OLD_REQUEST_WITHOUT_EXAMPLES,
        OLD_REQUEST_WITH_EXAMPLES,
    ]
    body = json.loads(sent[0])
    assert body["model"] == QWEN  # as named above
    assert body["messages"][0]["content"] == draft.SYSTEM.format(task=draft.TASK_ASK)
    assert body["format"] == {
        "type": "object",
        "properties": {"english": {"type": "string"}},
        "required": ["english"],
    }
    assert "Usual kind" not in body["messages"][-1]["content"]
    for out in (with_examples, without, hinted):
        assert sorted(out) == OLD_KEYS  # no 'kind' in the result
        assert out["draft"] == DRAFT


# ---------------------------------------------------------------- kind-first mode on
def test_the_kind_prompt_differs_from_the_normal_one_only_in_the_answer_line():
    assert draft.SYSTEM_KIND != draft.SYSTEM  # the answer line was found and changed
    back = draft.SYSTEM_KIND.replace('{{"kind": "...", "english": "..."}}', '{{"english": "..."}}')
    assert back == draft.SYSTEM
    assert list(draft.KIND_CHOICES)[-1] == "other" and len(draft.KIND_CHOICES) == 10
    for kind, words in draft.KIND_CHOICES.items():
        assert f"{kind} = {words}" in draft.TASK_ASK_KIND


def test_kind_mode_on_asks_for_the_kind_first(fake_ollama):
    sent, reply = fake_ollama
    normal = draft.first_message(EMAIL, "Hermetingsverzoek", examples=EXAMPLES)
    reply["kind"] = "measure"
    examples = [
        (EXAMPLES[0][0], json.dumps({"kind": "measure", "english": "Could you re-measure?"}))
    ]
    out = draft.first_message(
        EMAIL, "Hermetingsverzoek", examples=examples, kind_mode=True, hint=HINT
    )
    old, body = json.loads(sent[0]), json.loads(sent[1])
    system = body["messages"][0]["content"]
    assert system == draft.SYSTEM_KIND.format(task=draft.TASK_ASK_KIND)
    assert system.endswith('Answer only as JSON: {"kind": "...", "english": "..."}')
    assert body["format"]["required"] == ["kind", "english"]
    assert body["format"]["properties"]["kind"]["enum"] == list(draft.KIND_CHOICES)
    assert body["messages"][-1]["content"] == old["messages"][-1]["content"] + (
        f"\nUsual kind for this request: {HINT}"
    )
    assert body["messages"][1:-1] == [
        {"role": "user", "content": examples[0][0]},
        {"role": "assistant", "content": examples[0][1]},
    ]
    for key in ("model", "stream", "think", "options"):
        assert body[key] == old[key]  # the same model and the same settings
    assert out["kind"] == "measure"
    assert out["draft"] == normal["draft"] == DRAFT  # values back and form lines as before


def test_kind_mode_without_a_hint_adds_no_hint_line(fake_ollama):
    sent, reply = fake_ollama
    draft.first_message(EMAIL, None, examples=[])
    reply["kind"] = "measure"
    out = draft.first_message(EMAIL, None, examples=[], kind_mode=True)
    assert json.loads(sent[1])["messages"][-1] == json.loads(sent[0])["messages"][-1]
    assert out["kind"] == "measure" and out["draft"] == DRAFT


def test_kind_mode_keeps_the_safety_check(fake_ollama):
    _sent, reply = fake_ollama
    reply.update({"kind": "count", "english": "Please count the <<COUNT_Z>> items."})
    out = draft.first_message(EMAIL, None, examples=[], kind_mode=True, hint=HINT)
    assert out["draft"] is None
    assert out["problems"] == ["markers the model made up: ['<<COUNT_Z>>']"]
    assert out["kind"] == "count"


def test_kind_mode_without_a_kind_in_the_answer_gives_no_draft(fake_ollama):
    _sent, reply = fake_ollama  # the answer holds 'english' only
    out = draft.first_message(EMAIL, None, examples=[], kind_mode=True)
    assert out["draft"] is None
    assert out["problems"] == ["the model's answer was cut off"]
    assert "kind" not in out
