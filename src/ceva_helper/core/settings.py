"""Where the helper finds its data and the local AI models.

Change these with environment variables, never in the code, so the same code runs on every laptop:
    CEVA_DATA_DIR     the folder with CEVA's files (01 Tickets, 02 Request and Action text, 03 Reference)
                      and our own data folders (10, 11)
                      default: the folder "data" in the code folder, next to src/ (in .gitignore)
    OLLAMA_URL        the local Ollama server; default http://127.0.0.1:11434 (this laptop only)
    CEVA_EMBED_MODEL  the embedding model in Ollama for the meaning model (ensemble.py); default
                      QWEN3_EMBED_MODEL below (Qwen3-Embedding 4B, decision 0012). bge-m3, the model of the
                      8 Nov to 27 Nov measurements, is still accepted by ceva-train
    CEVA_DRAFT_MODEL  the model that writes the draft message (draft.py); ceva-check-setup
                      checks the same one; default DEFAULT_DRAFT_MODEL below (Ministral 3 14B in
                      Ollama), or DEFAULT_VLLM_DRAFT_MODEL when CEVA_DRAFT_BACKEND is vllm
    CEVA_DRAFT_BACKEND  which local server writes the draft: "ollama" (default) or "vllm" (decision 0008)
    VLLM_URL          the local vLLM server, only used when CEVA_DRAFT_BACKEND is vllm; default
                      http://127.0.0.1:8000 (this laptop only)
    CEVA_VLLM_SERVERS only with CEVA_DRAFT_BACKEND=vllm: one vLLM server per draft button, as
                      model@address pairs separated by commas (decision 0011), for example
                      mistralai/Ministral-3-8B-Instruct-2512@http://ceva-vllm-8b:8000,
                      mistralai/Ministral-3-14B-Instruct-2512@http://ceva-vllm-14b:8000.
                      Empty (default): one server, VLLM_URL, with the CEVA_DRAFT_MODEL
    CEVA_VLLM_TRUSTED_HOSTS  only for the platform (decision 0011): the one service name (for example
                      ceva-vllm) that VLLM_URL may point at besides this laptop. Empty (default) means
                      127.0.0.1, localhost and ::1 only
    CEVA_HIDE_EANS    set to 1 to show every 13-digit number (an EAN) on the agent card as
                      "[13-digit number hidden]", for a screenshot or a shared screen; by default
                      the real numbers are shown
    CEVA_DRAFT_TIMEOUT  seconds the draft waits for the model (default 180); a CPU server needs more for
                      the first draft, which also loads the model
    CEVA_TICKETS_FILE the ticket list export (xlsx, sheet "first line call"); default the 5 Oct file in 01 Tickets
    CEVA_TEXT_FILE    the Request and Action text export (csv: naam, verzoek, actie); default the 3 Oct file in 02
    CEVA_TEST_START   the build learns from tickets before this day and tests on the ones from it; default 2026-07-01

The files that ship inside the package (registry.yaml and rules/learned_rules.json in this folder)
are found with importlib.resources, so they are found the same way in every install.
"""

import math
import os
import re
import socket
import urllib.parse
import urllib.request
from importlib.resources import files
from pathlib import Path


def project_dir(start=None):
    """The code folder: the nearest folder upwards with a pyproject.toml (uv finds it the same way).

    We look upwards from this file first. In the code folder it sits in src/ceva_helper/core, so
    this finds the code folder from whatever folder you run a command in. Only when there is no
    pyproject.toml above this file (an installed copy outside a project) we look upwards from the
    folder you run the command in, and with none there either, that folder itself.
    """
    starts = [Path(start)] if start else [Path(__file__).parent, Path.cwd()]
    for begin in starts:
        here = begin.resolve()
        for folder in (here, *here.parents):
            if (folder / "pyproject.toml").is_file():
                return folder
    return starts[-1].resolve()


PROJECT_DIR = project_dir()  # the code folder (the one with pyproject.toml)
REPO = PROJECT_DIR  # the same folder, under the name the notebook uses
# the package itself (src/ceva_helper) and the files that ship inside it (package data)
PACKAGE_DIR = Path(str(files("ceva_helper")))
PACKAGE_DATA = files("ceva_helper.core")
REGISTRY_FILE = PACKAGE_DATA / "registry.yaml"
RULES_FILE = PACKAGE_DATA / "rules" / "learned_rules.json"
# CEVA's supplier list as a dictionary (written by ceva-import-suppliers); data, not code
SUPPLIERS_PY = PACKAGE_DIR / "lists" / "suppliers.py"
DATA_DIR = Path(os.environ.get("CEVA_DATA_DIR", PROJECT_DIR / "data"))
MADE_UP_DIR = PROJECT_DIR / "made_up_data"  # default folder of ceva-made-up-data
SIM_DIR = DATA_DIR / "10 Simulated TOPdesk (Plan B)"
FIRST_MESSAGE_FILE = (
    DATA_DIR / "11 First message to colleague" / "first_message_to_colleague.parquet"
)
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
# the meaning model (decision 0012): Qwen3-Embedding (Alibaba, Apache 2.0) replaced bge-m3 as the default.
# Sizes in Ollama: 0.6b (1,024 numbers per email), 4b (2,560) and 8b (4,096). Not measured on CEVA's tickets yet.
QWEN3_EMBED_MODEL = "qwen3-embedding:4b"
# bge-m3 (1,024 numbers): the meaning model of every measurement before decision 0012 (the field scores of
# 8 to 27 Nov and the draft benchmark's "close in meaning" scores). ceva-train still accepts it.
BGE_M3_EMBED_MODEL = "bge-m3"
BENCHMARK_EMBED_MODEL = (
    BGE_M3_EMBED_MODEL  # the draft benchmark's meaning scores were set with it: pinned
)
EMBED_MODEL = os.environ.get("CEVA_EMBED_MODEL", "").strip() or QWEN3_EMBED_MODEL


def embed_model_ok(tag):
    """True when ceva-train may train the meaning model with this Ollama tag: bge-m3 or Qwen3-Embedding."""
    name, _, version = (tag or "").strip().lower().partition(":")
    if name == BGE_M3_EMBED_MODEL:
        return version in ("", "latest")
    return name == "qwen3-embedding" or name.startswith("hf.co/qwen/qwen3-embedding-")


# the draft model: Ministral 3 14B Instruct 2512 (Mistral AI, 4-bit); an empty CEVA_DRAFT_MODEL (or
# only spaces) also means this one. The Qwen model it replaced stays here for the benchmark rows
# and the tests that were measured with it.
DEFAULT_DRAFT_MODEL = "hf.co/mistralai/Ministral-3-14B-Instruct-2512-GGUF:Q4_K_M"
QWEN_DRAFT_MODEL = "hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M"
MINISTRAL_8B_DRAFT_MODEL = "hf.co/mistralai/Ministral-3-8B-Instruct-2512-GGUF:Q4_K_M"
# the two draft buttons of the agent card (label, Ollama tag): the same message written by each model
DRAFT_BUTTON_MODELS = (
    ("Ministral 3 8B", MINISTRAL_8B_DRAFT_MODEL),
    ("Ministral 3 14B", DEFAULT_DRAFT_MODEL),
)
# Qwen3-8B (Alibaba, Apache 2.0), the model of https://recipes.vllm.ai/Qwen/Qwen3-8B. Not benchmarked
# and not the default (decision 0006 point 3 and decision 0008): switch it on with the settings.
QWEN3_8B_DRAFT_MODEL = "hf.co/Qwen/Qwen3-8B-GGUF:Q4_K_M"  # the Ollama tag (about 5 GB, 4-bit)
DEFAULT_VLLM_DRAFT_MODEL = "Qwen/Qwen3-8B"  # the vLLM model id of the recipe (BF16, about 16 GB)
VLLM_QWEN3_8B_AWQ_MODEL = (
    "Qwen/Qwen3-8B-AWQ"  # 4-bit (about 6 GB): the one that can fit 8 GB of VRAM
)
DRAFT_BACKENDS = ("ollama", "vllm")
DRAFT_BACKEND = os.environ.get("CEVA_DRAFT_BACKEND", "").strip().lower() or "ollama"
if DRAFT_BACKEND not in DRAFT_BACKENDS:
    raise SystemExit(
        f"CEVA_DRAFT_BACKEND is {DRAFT_BACKEND!r}. Use one of: {', '.join(DRAFT_BACKENDS)} "
        "(or remove it for ollama)."
    )
VLLM_URL = os.environ.get("VLLM_URL", "").strip() or "http://127.0.0.1:8000"
# the two Ministral 3 models as vLLM serves them (Mistral AI weights), and the labels of their buttons
MINISTRAL_8B_VLLM_MODEL = "mistralai/Ministral-3-8B-Instruct-2512"
MINISTRAL_14B_VLLM_MODEL = "mistralai/Ministral-3-14B-Instruct-2512"
VLLM_BUTTON_LABELS = {
    MINISTRAL_8B_VLLM_MODEL: "Ministral 3 8B",
    MINISTRAL_14B_VLLM_MODEL: "Ministral 3 14B",
}


def _vllm_servers(text):
    """The (model, address) pairs of CEVA_VLLM_SERVERS, checked one by one (decision 0011)."""
    servers = []
    for item in text.replace(" ", ",").split(","):
        item = item.strip()
        if not item:
            continue
        model, at, address = item.partition("@")
        address = address.strip().rstrip("/")
        if not (at and model.strip() and address.startswith(("http://", "https://"))):
            raise SystemExit(
                f"CEVA_VLLM_SERVERS has {item!r}. Write model@address pairs, for example "
                "mistralai/Ministral-3-8B-Instruct-2512@http://ceva-vllm-8b:8000."
            )
        if model.strip() in [m for m, _ in servers]:
            raise SystemExit(f"CEVA_VLLM_SERVERS names {model.strip()!r} twice.")
        servers.append((model.strip(), address))
    return tuple(servers)


VLLM_SERVERS = _vllm_servers(os.environ.get("CEVA_VLLM_SERVERS", ""))


def _is_ipv4_literal(name):
    """True when the resolver reads the name as an IPv4 address (decimal, octal, hex, short forms)."""
    try:
        socket.inet_aton(name)
    except OSError:
        return False
    return True


def _trusted_hosts(text):
    """The service names of CEVA_VLLM_TRUSTED_HOSTS (decision 0011), checked one by one.

    Only a bare service name of the platform's own network is accepted: letters, digits and
    hyphens, no dot (so never an internet name) and never an address in disguise: not only
    digits, not a hex form (0x08080808) and nothing the resolver reads as an IPv4 address.
    """
    hosts = []
    for name in text.replace(" ", ",").split(","):
        name = name.strip().lower()
        if not name:
            continue
        if (
            not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", name)
            or name.isdigit()
            or name.startswith("0x")
            or _is_ipv4_literal(name)
        ):
            raise SystemExit(
                f"CEVA_VLLM_TRUSTED_HOSTS has {name!r}. Use only the plain service name of the "
                "vLLM service in the stack (for example ceva-vllm): no dots, no address."
            )
        hosts.append(name)
    return tuple(hosts)


# Only the vLLM server of the draft may be one of these (never OLLAMA_URL): on the platform every
# service of the stack is its own container, so the model server cannot be on 127.0.0.1.
VLLM_TRUSTED_HOSTS = _trusted_hosts(os.environ.get("CEVA_VLLM_TRUSTED_HOSTS", ""))


def _timeout_seconds(text, default=180):
    """CEVA_DRAFT_TIMEOUT as a number of seconds; a missing or unusable value means the default."""
    try:
        value = float(text)
    except ValueError:
        return default
    # nan, inf and 0 or less mean nothing to a socket (inf even raises OverflowError); one day at most
    return min(value, 86400.0) if math.isfinite(value) and value > 0 else default


DRAFT_TIMEOUT = _timeout_seconds(os.environ.get("CEVA_DRAFT_TIMEOUT", ""))
# an Ollama tag means nothing to vLLM, so each backend has its own default model
DRAFT_MODEL = os.environ.get("CEVA_DRAFT_MODEL", "").strip() or (
    DEFAULT_VLLM_DRAFT_MODEL if DRAFT_BACKEND == "vllm" else DEFAULT_DRAFT_MODEL
)
# the two export files the build reads; a newer export can keep its own file name
TICKETS_FILE = Path(
    os.environ.get("CEVA_TICKETS_FILE")
    or DATA_DIR / "01 Tickets" / "2026-10-05 Logged tickets 2025-2026 (with Site).xlsx"
)
TEXT_FILE = Path(
    os.environ.get("CEVA_TEXT_FILE")
    or DATA_DIR
    / "02 Request and Action text"
    / "2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv"
)
TEST_START = os.environ.get("CEVA_TEST_START") or "2026-07-01"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
# the agent card shows real EANs by default (the agent copies them into the message); set
# CEVA_HIDE_EANS=1 to hide them again, for example in a screenshot
HIDE_EANS = os.environ.get("CEVA_HIDE_EANS", "").strip().lower() in ("1", "true", "yes", "on")


def vllm_servers():
    """The vLLM servers of the draft buttons, as (model, address) pairs: CEVA_VLLM_SERVERS, or the one VLLM_URL."""
    return VLLM_SERVERS or ((DRAFT_MODEL, VLLM_URL),)


def vllm_url_for(model, default=None):
    """The address of the vLLM server that serves this model (CEVA_VLLM_SERVERS), else VLLM_URL."""
    for name, address in VLLM_SERVERS:
        if name == model:
            return address
    return VLLM_URL if default is None else default


def vllm_server_setting():
    """The name of the setting that holds the vLLM address(es), for messages."""
    return "CEVA_VLLM_SERVERS" if VLLM_SERVERS else "VLLM_URL"


def one_model_at_a_time():
    """True when the draft models share one server that holds one model in memory (Ollama)."""
    return DRAFT_BACKEND != "vllm"


def vllm_host_ok(url=None):
    """True when the vLLM address is this laptop, or the trusted service name of the platform."""
    host = urllib.parse.urlsplit(VLLM_URL if url is None else url).hostname or ""
    return host in LOCAL_HOSTS or host in VLLM_TRUSTED_HOSTS


def hide_eans():
    """True when the agent card must hide every 13-digit number (CEVA_HIDE_EANS)."""
    return HIDE_EANS


def draft_buttons():
    """The draft buttons of the agent card: (label, model) pairs.

    With vLLM there is one button per server of CEVA_VLLM_SERVERS (the two Ministral models on the
    platform), or one for the draft model, because the Ollama tags of DRAFT_BUTTON_MODELS mean
    nothing to vLLM. A button is labelled with the model's friendly name, else its id.
    """
    if DRAFT_BACKEND == "vllm":
        return tuple(
            (VLLM_BUTTON_LABELS.get(model, model.rsplit("/", 1)[-1]), model)
            for model, _address in vllm_servers()
        )
    return DRAFT_BUTTON_MODELS


def draft_server():
    """The (setting name, address) of the server that writes the draft: Ollama or, if chosen, vLLM."""
    if DRAFT_BACKEND == "vllm":
        return vllm_server_setting(), ", ".join(address for _model, address in vllm_servers())
    return "OLLAMA_URL", OLLAMA_URL


def draft_server_problem():
    """None when the server that writes the draft is on this laptop, else a one-line reason (no draft)."""
    name, url = draft_server()
    if DRAFT_BACKEND == "vllm":
        allowed = all(vllm_host_ok(address) for _model, address in vllm_servers())
    else:
        allowed = (urllib.parse.urlsplit(url).hostname or "") in LOCAL_HOSTS
    if not allowed:
        return f"{name} is not this laptop, so no draft"
    return None


def local_ollama_only(url=None):
    """Make sure every call to Ollama (and to vLLM, when it writes the drafts) stays on this laptop.

    Call it before the first call. We send the email text to Ollama, and to vLLM when
    CEVA_DRAFT_BACKEND is vllm. So we stop when OLLAMA_URL (or that VLLM_URL) points at another
    computer. The one exception is the platform (decision 0011): VLLM_URL may be a service name
    listed in CEVA_VLLM_TRUSTED_HOSTS, which is only reachable inside the platform's own network.
    We also make every urllib call in this program skip the proxy settings of the laptop
    (company or guest network), so a proxy never gets that text. Tests that replace
    urllib.request.urlopen keep working. With a url given, only that address is checked.
    """
    checks = [("OLLAMA_URL", OLLAMA_URL if url is None else url, "http://127.0.0.1:11434")]
    if url is None and DRAFT_BACKEND == "vllm":
        checks += [
            (vllm_server_setting(), address, "http://127.0.0.1:8000")
            for _model, address in vllm_servers()
        ]
    for name, address, example in checks:
        host = urllib.parse.urlsplit(address).hostname or ""
        trusted = VLLM_TRUSTED_HOSTS if name != "OLLAMA_URL" else ()
        if host not in LOCAL_HOSTS and host not in trusted:
            raise SystemExit(
                f"{name} is {address}, which is not this laptop. Set it to {example} (or remove "
                "it): the email text must never leave the laptop."
            )
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
