"""Tests of docker/start.sh (the start command of the image) with a made-up `ollama` program.

The script is run with sh; on a laptop without sh the tests are skipped.
"""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "docker" / "start.sh"
SH = shutil.which("sh")
pytestmark = pytest.mark.skipif(SH is None, reason="no sh on this laptop")


def run_script(tmp_path, models, extra_env=None, command=("echo", "page started")):
    """Run start.sh with a stub ollama on the PATH. Returns (stdout, the stub's log lines)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "stub.log"
    stub = bin_dir / "ollama"
    stub.write_text(
        '#!/bin/sh\necho "ollama $* [models=$OLLAMA_MODELS]" >> "$STUBLOG"\n'
        '[ "$1" = serve ] && sleep 1\n[ "$1" = pull ] && [ "$2" = bad ] && exit 1\nexit 0\n',
        newline="\n",
    )
    stub.chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", STUBLOG=str(log))
    env.pop("CEVA_OLLAMA_MODEL", None)
    if models is not None:
        env["CEVA_OLLAMA_MODEL"] = models
    env.update(extra_env or {})
    done = subprocess.run(  # noqa: S603  (our own script and a stub program)
        [SH, str(SCRIPT), *command], env=env, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    for _ in range(50):  # the pulls run in the background, after the command has started
        if log.exists() and log.read_text().count("ollama pull") >= (
            len(models.replace(",", " ").split()) if models else 0
        ):
            break
        time.sleep(0.1)
    return done.stdout, (log.read_text().splitlines() if log.exists() else [])


def test_without_a_model_nothing_is_started(tmp_path):
    out, log = run_script(tmp_path, None)
    assert out.strip() == "page started" and log == []


def test_every_model_is_pulled_in_order_and_the_page_starts_first(tmp_path):
    writable = tmp_path / "models"
    writable.mkdir()
    out, log = run_script(tmp_path, "tagA,tagB tagC", {"OLLAMA_MODELS": str(writable)})
    assert out.startswith("page started")
    assert [line.split(" [")[0] for line in log if "serve" not in line and "list" not in line] == [
        "ollama pull tagA",
        "ollama pull tagB",
        "ollama pull tagC",
    ]
    assert all(f"[models={writable}]" in line for line in log)  # a writable folder is kept


def test_a_folder_that_is_not_writable_falls_back_to_tmp_and_says_so(tmp_path):
    out, log = run_script(
        tmp_path, "tagA", {"OLLAMA_MODELS": str(tmp_path / "no" / "such" / "dir")}
    )
    assert "using /tmp/models" in out
    assert all("[models=/tmp/models]" in line for line in log)


def test_a_failed_pull_is_said_and_does_not_stop_the_next_one(tmp_path):
    writable = tmp_path / "models"
    writable.mkdir()
    out, log = run_script(tmp_path, "bad,good", {"OLLAMA_MODELS": str(writable)})
    pulls = [line.split(" [")[0] for line in log if line.startswith("ollama pull")]
    assert pulls == ["ollama pull bad", "ollama pull good"]
    assert "pull of bad FAILED" in out and "model ready: good" in out
