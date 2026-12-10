"""Tests of what the helper asks the local Ollama server, and of the guards around it.

Covers fields/ensemble.py (the embedding request, num_ctx and num_batch, the model check, the
token check, one vector cache per model and per settings), core/settings.py (Ollama on this
laptop only, never through a proxy) and commands/train.py (ceva-train: bge-m3 only).
Made-up data only. No Ollama and no model downloads: every Ollama call is replaced by a small fake.
"""

import http.server
import io
import json
import threading
import urllib.error
import urllib.request

import numpy as np
import pytest

from ceva_helper.commands import train
from ceva_helper.core import settings
from ceva_helper.fields import ensemble as ens


@pytest.fixture(autouse=True)
def default_opener(monkeypatch):
    """Every test starts with urllib's own opener; the no-proxy opener of a test never leaks out."""
    monkeypatch.setattr(urllib.request, "_opener", None)  # pytest puts the old value back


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


def http_error(code, message):
    """A fake Ollama error answer (HTTP code + JSON error text)."""
    body = io.BytesIO(json.dumps({"error": message}).encode())
    return urllib.error.HTTPError("http://127.0.0.1:11434", code, message, None, body)


# ================================================================ ensemble.py: the text and the request
def test_embed_text_defaults_give_the_8_nov_text():
    parts = {"subject": "Retour kwijt", "body": "x" * 3000}
    text = ens.embed_text(parts, "our_type_none")
    assert text == f"Retour kwijt\n{'x' * 3000}"[: ens.MAX_CHARS] + "\nour_type_none"
    assert ens.embed_text(parts, "w", ens.MAX_CHARS, "") == ens.embed_text(parts, "w")


def test_embed_text_prefix_and_max_chars():
    parts = {"subject": "S", "body": "y" * 3000}
    text = ens.embed_text(parts, "our_type_none", max_chars=1600, prefix="query: ")
    assert text.startswith("query: S\n")
    assert text.endswith("\nour_type_none")  # our words survive the shorter cut
    assert len(text) == len("query: ") + 1600 + len("\nour_type_none")
    assert ens.embed_text({"subject": "", "body": " "}, prefix="query: ") == f"query: {ens.EMPTY}"


def test_ollama_embed_request_is_unchanged_by_default(monkeypatch):
    sent = []

    def fake_urlopen(request, timeout=0):
        sent.append(json.loads(request.data))
        return answer({"embeddings": [[0.6, 0.8]] * len(sent[-1]["input"])})

    monkeypatch.setattr(ens.urllib.request, "urlopen", fake_urlopen)
    vecs = ens.ollama_embed(["een", "twee"], "made-up-embed")
    assert vecs.shape == (2, 2)
    assert sent[0] == {
        "model": "made-up-embed",
        "input": ["een", "twee"],
        "options": {"num_ctx": 2048},
    }  # exactly the 8 Nov request: no truncate field, no prefix
    ens.ollama_embed(["drie"], "made-up-embed", num_ctx=4096)
    assert sent[1]["options"] == {"num_ctx": 4096, "num_batch": 4096}  # Ollama cuts at num_batch
    ens.ollama_embed(["vier"], "made-up-embed", num_ctx=1024)
    assert sent[2]["options"] == {"num_ctx": 1024}


def test_embed_options_ask_num_batch_only_above_2048():
    assert ens.embed_options() == {"num_ctx": 2048}  # the 8 Nov request, unchanged
    assert ens.embed_options(1024) == {"num_ctx": 1024}
    assert ens.embed_options(8192) == {"num_ctx": 8192, "num_batch": 8192}


# ================================================================ ensemble.py: what Ollama says about a model
def test_ollama_show_reads_capabilities_context_and_size(monkeypatch):
    def fake_urlopen(request, timeout=0):
        assert json.loads(request.data) == {"model": "made-up-embed"}
        return answer(
            {
                "capabilities": ["embedding"],
                "model_info": {
                    "general.architecture": "bert",
                    "bert.context_length": 512,
                    "bert.embedding_length": 1024,
                },
            }
        )

    monkeypatch.setattr(ens.urllib.request, "urlopen", fake_urlopen)
    assert ens.ollama_show("made-up-embed") == {
        "found": True,
        "capabilities": ["embedding"],
        "architecture": "bert",
        "context_length": 512,
        "vector_size": 1024,
    }


def test_ollama_show_missing_model_and_no_ollama(monkeypatch):
    def not_found(request, timeout=0):
        raise http_error(404, "model 'made-up' not found")

    monkeypatch.setattr(ens.urllib.request, "urlopen", not_found)
    assert ens.ollama_show("made-up") == {"found": False}

    def refused(request, timeout=0):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(ens.urllib.request, "urlopen", refused)
    assert ens.ollama_show("made-up") is None


def test_token_check_counts_the_texts_over_the_limit(monkeypatch):
    sent = []

    def fake_urlopen(request, timeout=0):
        body = json.loads(request.data)
        sent.append(body)
        text = body["input"][0]
        if text == "broken":
            raise http_error(500, "something else")
        if len(text) > 40:  # the made-up model's limit
            raise http_error(400, "the input length exceeds the context length")
        return answer({"embeddings": [[1.0]], "prompt_eval_count": len(text)})

    monkeypatch.setattr(ens.urllib.request, "urlopen", fake_urlopen)
    texts = ["kort", "x" * 41, "nog een korte tekst", "y" * 100, "broken"]
    out = ens.token_check(texts, "made-up-embed", num_ctx=512)
    assert out == {
        "checked": 5,
        "over_limit": 2,
        "failed": 1,
        "tokens_median": 11,  # median of 4 and 19 tokens (the fake counts characters)
        "tokens_max": 19,
    }
    assert all(len(b["input"]) == 1 and b["truncate"] is False for b in sent)
    assert all(b["options"] == {"num_ctx": 512} for b in sent)


def test_token_check_counts_413_as_over_the_limit(monkeypatch):
    def fake_urlopen(request, timeout=0):
        raise http_error(413, "the input length exceeds the context length")

    monkeypatch.setattr(ens.urllib.request, "urlopen", fake_urlopen)
    out = ens.token_check(["x" * 50], "made-up-embed", num_ctx=8192)
    assert out["over_limit"] == 1 and out["failed"] == 0


# ================================================================ ensemble.py: one cache per model and per settings
def keyword_embed(texts):
    """A deterministic made-up 'embedding': counts of a few words, made unit length."""
    words = ["hermeten", "omstickeren", "missend", "surplus", "voorraad", "informatie"]
    out = np.array([[t.lower().count(w) for w in words] + [1.0] for t in texts], dtype=np.float32)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def test_cache_of_one_model_is_never_used_for_another(tmp_path):
    path = tmp_path / "v.npz"
    ens.VectorCache(path, "model-a").get(["M1", "M2"], ["een", "twee"], embed_fn=keyword_embed)
    before = path.read_bytes()
    calls = []

    def counting(texts):
        calls.extend(texts)
        return keyword_embed(texts)

    other = ens.VectorCache(path, "model-b")
    assert not other.vectors  # the vectors of model-a are never used for model-b
    with pytest.raises(ValueError, match="never overwrite"):
        other.get(["M1", "M2"], ["een", "twee"], embed_fn=counting)
    assert calls == [] and path.read_bytes() == before  # nothing embedded, the file untouched


def test_cache_settings_are_kept_apart_and_the_default_file_is_unchanged(tmp_path):
    path = tmp_path / "v.npz"
    ens.VectorCache(path, "made-up").get(["M1"], ["een"], embed_fn=keyword_embed)
    with np.load(path) as z:
        assert sorted(z.files) == ["hashes", "keys", "model", "vectors"]  # no settings field
    assert ens.VectorCache(path, "made-up").vectors  # the default reads it back
    # a file made with other settings is ignored
    assert not ens.VectorCache(path, "made-up", settings="_n4096").vectors

    other = tmp_path / "w.npz"
    ens.VectorCache(other, "made-up", settings="_n4096").get(
        ["M1"], ["een"], embed_fn=keyword_embed
    )
    with np.load(other) as z:
        assert str(z["settings"]) == "_n4096"
    assert ens.VectorCache(other, "made-up", settings="_n4096").vectors
    assert not ens.VectorCache(other, "made-up").vectors


# ================================================================ settings.py: Ollama on this laptop only
class OllamaHandler(http.server.BaseHTTPRequestHandler):
    """A made-up Ollama on 127.0.0.1 that only knows /api/show."""

    def do_POST(self):  # noqa: N802  (the name is set by http.server)
        """Answer /api/show for every model."""
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = json.dumps({"capabilities": ["embedding"], "model_info": {}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Keep the test output quiet."""


def test_local_ollama_only_skips_the_proxy(monkeypatch):
    server = http.server.HTTPServer(("127.0.0.1", 0), OllamaHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for name in ("NO_PROXY", "no_proxy", "http_proxy"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")  # a proxy that does not answer
        # without the guard the request goes to the proxy and fails
        assert ens.ollama_show("made-up-embed", url=url) is None
        settings.local_ollama_only(url)
        handlers = urllib.request._opener.handlers  # noqa: SLF001  (the opener urlopen uses now)
        # an empty ProxyHandler has nothing to add, so urllib keeps no proxy step at all
        assert not [h for h in handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies]
        # with the guard the same request goes straight to Ollama on this laptop
        assert ens.ollama_show("made-up-embed", url=url)["found"] is True
    finally:
        server.shutdown()
        server.server_close()


def test_local_ollama_only_refuses_another_computer(monkeypatch, tmp_path):
    for url in ("http://10.1.2.3:11434", "http://made-up.example:11434"):
        with pytest.raises(SystemExit, match="not this laptop"):
            settings.local_ollama_only(url)
    settings.local_ollama_only("http://localhost:11434")  # this laptop is fine
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://10.1.2.3:11434")
    with pytest.raises(SystemExit, match="not this laptop"):
        train.main(["--sim", str(tmp_path)])
    assert list(tmp_path.iterdir()) == []  # nothing was made


# ================================================================ commands/train.py: bge-m3 or Qwen3-Embedding
def test_the_helper_trains_its_meaning_model_with_bge_m3_or_qwen3_embedding_only(tmp_path):
    for tag in ("made-up-embed", "mxbai-embed-large", "bge-m3:567m", "qwen3-embedding-evil", ""):
        with pytest.raises(SystemExit, match="bge-m3 or Qwen3-Embedding only"):
            train.main(["--embed-model", tag, "--sim", str(tmp_path)])


@pytest.mark.parametrize(
    ("tag", "ok"),
    [
        ("bge-m3", True),
        ("bge-m3:latest", True),
        ("BGE-M3", True),
        ("qwen3-embedding", True),
        ("qwen3-embedding:0.6b", True),
        ("qwen3-embedding:4b", True),
        ("qwen3-embedding:8b-q8_0", True),
        ("hf.co/Qwen/Qwen3-Embedding-8B-GGUF:Q8_0", True),
        ("bge-m3:567m", False),
        ("qwen3", False),
        ("qwen3-embedding-evil:4b", False),
        ("hf.co/evil/Qwen3-Embedding-8B-GGUF", False),
        ("nomic-embed-text", False),
        ("", False),
        (None, False),
    ],
)
def test_which_meaning_models_may_be_trained(tag, ok):
    assert settings.embed_model_ok(tag) is ok


def test_training_with_qwen3_embedding_gets_past_the_model_check(monkeypatch, tmp_path):
    """The same run with a Qwen3-Embedding tag is stopped by the next check (this Ollama), not the model."""
    monkeypatch.setattr(settings, "OLLAMA_URL", "http://10.1.2.3:11434")
    for tag in ("qwen3-embedding:4b", "qwen3-embedding:0.6b"):
        with pytest.raises(SystemExit, match="not this laptop"):
            train.main(["--embed-model", tag, "--sim", str(tmp_path)])


# ================================================================ the default meaning model (decision 0012)
def test_the_default_meaning_model_is_qwen3_embedding_and_bge_m3_stays_known():
    assert settings.QWEN3_EMBED_MODEL == "qwen3-embedding:4b"
    assert settings.EMBED_MODEL == settings.QWEN3_EMBED_MODEL  # conftest removed CEVA_EMBED_MODEL
    assert settings.BGE_M3_EMBED_MODEL == "bge-m3"
    assert settings.BENCHMARK_EMBED_MODEL == "bge-m3"  # the draft scores were set with it
    assert settings.embed_model_ok(settings.EMBED_MODEL)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "qwen3-embedding:4b"),
        ("", "qwen3-embedding:4b"),  # the message of ceva-train says "leave it empty"
        ("   ", "qwen3-embedding:4b"),
        (" qwen3-embedding:8b ", "qwen3-embedding:8b"),
        ("bge-m3", "bge-m3"),
    ],
)
def test_ceva_embed_model_is_a_setting(tmp_path, value, expected):
    import os
    import subprocess
    import sys

    env = {name: v for name, v in os.environ.items() if not name.startswith("CEVA_")}
    env.update(CEVA_DATA_DIR=str(tmp_path / "data"), PYTHONDONTWRITEBYTECODE="1")
    if value is not None:
        env["CEVA_EMBED_MODEL"] = value
    done = subprocess.run(  # noqa: S603  (our own interpreter and our own code)
        [
            sys.executable,
            "-c",
            "from ceva_helper.core import settings\nprint(settings.EMBED_MODEL)",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-500:]
    assert done.stdout.strip() == expected
