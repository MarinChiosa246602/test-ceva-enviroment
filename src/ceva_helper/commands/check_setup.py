"""Print a short fingerprint of this laptop's set-up, so every laptop runs the same thing.

Run it in the code folder (the one with pyproject.toml):

    uv run ceva-check-setup

Compare the lines between two laptops: the code, the lock file, Python, the packages, the
settings and the rules must be the same on both. It works with or without git. It reads only;
it writes nothing and sends nothing anywhere except one question to Ollama on this laptop
(127.0.0.1).
"""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import urllib.parse
import urllib.request
from importlib import metadata
from pathlib import Path

from ceva_helper.core.settings import (
    DATA_DIR,
    DRAFT_BACKEND,
    DRAFT_MODEL,
    EMBED_MODEL,
    OLLAMA_URL,
    PACKAGE_DIR,
    PROJECT_DIR,
    RULES_FILE,
    SIM_DIR,
    TEST_START,
    VLLM_SERVERS,
    VLLM_URL,
    vllm_host_ok,
)
from ceva_helper.lists.supplier_names import load_supplier_names, supplier_dict

ROOT = PROJECT_DIR  # the code folder (the one with pyproject.toml and uv.lock)

# DRAFT_MODEL comes from settings.py (CEVA_DRAFT_MODEL), so we check the same model draft.py uses.

# the runtime packages pinned in pyproject.toml
PACKAGES = (
    "pandas",
    "numpy",
    "scikit-learn",
    "joblib",
    "streamlit",
    "openpyxl",
    "pyyaml",
    "pyarrow",
    "matplotlib",
)
# the code that decides what the helper proposes: every .py file of the package and its
# registry, named by the path inside the package (the rules file has its own line)
CODE_FILES = ("**/*.py", "core/registry.yaml")
# CEVA's supplier list as a dictionary is data, not code: it has its own line
NOT_CODE = ("ceva_helper/lists/suppliers.py",)


def short_hash(path):
    """The first 12 characters of the SHA-256 of a text file, or 'missing'.

    Windows line ends are made Unix line ends first, as in code_hash(), so a checkout with
    Windows line ends gives the same short code as one with Unix line ends.
    """
    path = Path(path)
    if not path.exists():
        return "missing"
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]


def code_hash():
    """One short hash over the code files, so two copies can be compared without git.

    Every file is named by its path inside the package (ceva_helper/core/pipeline.py), so the
    hash does not depend on the folder the code sits in. Line ends are made the same first, so a
    copy with Windows line ends gives the same hash. Python's cache folders are skipped.
    """
    base = PACKAGE_DIR.parent
    files = {}
    for pattern in CODE_FILES:
        for path in PACKAGE_DIR.glob(pattern):
            name = path.relative_to(base).as_posix()
            if name in NOT_CODE or "__pycache__" in path.parts or not path.is_file():
                continue
            files[name] = path
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode())
        digest.update(files[name].read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12], len(files)


def supplier_dict_line():
    """The count and a short code of the list in lists/suppliers.py (not of the file itself).

    The code is made from the numbers and names only, so two laptops that made the file from
    the same list on different days show the same line.
    """
    table, problem = supplier_dict()
    if problem:
        return problem
    if not table:
        return "empty"
    rows = sorted((str(k), str(v)) for k, v in table.items())
    code = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return f"{len(table)} suppliers, list code {code}"


def git(*args):
    """One git answer, or None when git is not there or the command fails."""
    try:
        out = subprocess.run(  # noqa: S603  (fixed git arguments, no user input)
            ["git", *args],  # noqa: S607  (git from PATH, read-only commands)
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def ollama_models():
    """The model names Ollama has on this laptop, or None when it does not answer."""
    host = OLLAMA_URL.split("//")[-1].split(":")[0]
    if host not in ("127.0.0.1", "localhost"):
        return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(OLLAMA_URL.rstrip("/") + "/api/tags", timeout=3) as resp:  # noqa: S310
            return [m["name"] for m in json.loads(resp.read())["models"]]
    except (OSError, ValueError, KeyError):
        return None


def vllm_models():
    """The model ids the vLLM servers serve (only when they write the drafts), or None when none answers.

    One server (VLLM_URL), or every server of CEVA_VLLM_SERVERS (the platform); a server that is not
    this laptop (or the trusted service name) is never asked.
    """
    addresses = [address for _model, address in VLLM_SERVERS] or [VLLM_URL]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    served, answered = [], False
    for address in addresses:
        if not vllm_host_ok(address):
            continue
        try:
            with opener.open(address.rstrip("/") + "/v1/models", timeout=3) as resp:  # noqa: S310
                served += [m["id"] for m in json.loads(resp.read())["data"]]
            answered = True
        except (OSError, ValueError, KeyError):
            continue
    return served if answered else None


def main(argv=None):
    """Print the fingerprint (ceva-check-setup). Returns the exit code."""
    ap = argparse.ArgumentParser(
        prog="ceva-check-setup",
        description=(
            "Print a short fingerprint of this laptop's set-up (code, lock file, Python, packages, "
            "settings, rules), so two laptops can be compared. It reads only and writes nothing. "
            "It asks the local Ollama (OLLAMA_URL, this laptop only) which models it has, and the local "
            "vLLM (VLLM_URL) when CEVA_DRAFT_BACKEND is vllm."
        ),
    )
    ap.parse_args(argv)
    print("SET-UP FINGERPRINT (compare it between two machines)")
    digest, count = code_hash()
    print(f"  code files           : {digest} ({count} files in src/ceva_helper)")
    if git("rev-parse", "--is-inside-work-tree") == "true":
        branch = git("branch", "--show-current") or "(no branch)"
        commit = git("rev-parse", "--short", "HEAD") or "(no commit yet)"
        print(f"  branch / commit      : {branch} / {commit}")
        changed = git("status", "--porcelain", "--untracked-files=no", "--", ".")
        state = "unknown" if changed is None else ("YES, see git status" if changed else "none")
        print(f"  changed code files   : {state}")
    else:
        print("  git                  : not a git folder, so no branch or commit (see code files)")
    print(f"  uv.lock              : {short_hash(ROOT / 'uv.lock')}")
    print(f"  Python               : {platform.python_version()}")
    for name in PACKAGES:
        try:
            version = metadata.version(name)
        except metadata.PackageNotFoundError:
            version = "not installed"
        print(f"  {name:<20} : {version}")
    # the settings (settings.py), without full paths, so the lines can be compared
    if os.environ.get("CEVA_DATA_DIR"):
        source = "CEVA_DATA_DIR"
    elif PACKAGE_DIR.is_relative_to(ROOT):
        source = "default (data in the code folder)"
    else:  # an installed copy outside the code folder
        source = "default (data in the folder you ran this in; better set CEVA_DATA_DIR)"
    print(f"  data folder          : {source}, {'found' if DATA_DIR.exists() else 'not found'}")
    print(f"  OLLAMA_URL           : {OLLAMA_URL}")
    print(f"  meaning model        : {EMBED_MODEL}")
    print(f"  draft backend        : {DRAFT_BACKEND}")
    if DRAFT_BACKEND == "vllm":
        if VLLM_SERVERS:
            for model, address in VLLM_SERVERS:
                print(f"  vLLM server          : {model} at {address}")
        else:
            print(f"  VLLM_URL             : {VLLM_URL}")
    print(f"  draft model          : {DRAFT_MODEL}")
    print(f"  test start (build)   : {TEST_START}")
    store = SIM_DIR / "helper_store.sqlite"
    rules = Path(os.environ.get("CEVA_RULES_FILE") or RULES_FILE)
    if store.exists():
        print("  rules from           : the data folder (helper_store.sqlite)")
    else:
        print(f"  rules from           : the rules file {rules.name} ({short_hash(rules)})")
    _names, note = load_supplier_names()  # the note says where the list came from
    print(f"  CEVA supplier list   : {note}")
    print(f"  lists/suppliers.py   : {supplier_dict_line()}")
    print(
        f"  field model file     : {'yes' if (SIM_DIR / 'field_model.joblib').exists() else 'no'}"
    )
    print(
        f"  CEVA_TEXT_MODE set   : {os.environ.get('CEVA_TEXT_MODE') or 'no (good: use --text-mode)'}"
    )
    models = ollama_models()
    if models is None:
        print("  Ollama               : not answering (only needed for field models and the draft)")
    else:
        embed = [m for m in models if m.split(":")[0] == EMBED_MODEL.split(":")[0]]
        print(f"  Ollama models        : {len(models)} installed")
        label = f"Ollama {EMBED_MODEL.split(':')[0]}".ljust(21)
        print(f"  {label}: {'yes (' + ', '.join(embed) + ')' if embed else 'no'}")
        if DRAFT_BACKEND == "ollama":  # with vLLM the draft model is not in Ollama
            print(f"  Ollama draft model   : {'yes' if DRAFT_MODEL in models else 'no'}")
    if DRAFT_BACKEND == "vllm":
        served = vllm_models()
        if served is None:
            print("  vLLM                 : not answering (needed for the draft)")
        else:
            print(f"  vLLM models          : {len(served)} served")
            print(f"  vLLM draft model     : {'yes' if DRAFT_MODEL in served else 'no'}")
    print(f"  OLLAMA_NO_CLOUD      : {os.environ.get('OLLAMA_NO_CLOUD') or 'not set'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
