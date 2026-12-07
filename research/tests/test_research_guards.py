"""The research scripts that learn from the export refuse to start in live text mode.

The same guard as for ceva-build and ceva-train (tests/test_text_mode.py), for the two exam
scripts in research/. Each script runs in a new Python with CEVA_TEXT_MODE=live on an EMPTY,
made-up data folder: it must stop with a clear message and make nothing.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

RESEARCH = Path(__file__).resolve().parents[1]
ROOT = RESEARCH.parent


@pytest.mark.parametrize(
    "script",
    [RESEARCH / "compare_rules_vs_words.py", RESEARCH / "embed_vs_words.py"],
    ids=lambda p: p.name,
)
def test_exam_scripts_refuse_live_mode(tmp_path, script):
    env = dict(
        os.environ, CEVA_DATA_DIR=str(tmp_path), CEVA_TEXT_MODE="live", PYTHONDONTWRITEBYTECODE="1"
    )
    done = subprocess.run(  # noqa: S603  (our own interpreter and our own script)
        [sys.executable, str(script)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode != 0
    assert "export text only" in done.stderr
    assert script.name in done.stderr
    assert list(tmp_path.iterdir()) == []  # nothing was made in the (empty) data folder
