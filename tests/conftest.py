"""Shared set-up for every test: the same settings on every laptop, and no Ollama.

pytest reads this file before it imports any test file, so before anything imports ceva_helper.
The settings are read when the package is imported, so they are set here, at the top:
  - every CEVA_* environment variable of this laptop is removed (data folder, export files,
    supplier file, rules file, text mode, meaning model, draft model, test start), so the tests
    never read CEVA's real files and give the same results everywhere;
  - VLLM_URL is removed too (the tests expect its default, 127.0.0.1:8000);
  - OLLAMA_URL points at a closed port on this laptop (127.0.0.1:9), so no test can reach a
    running Ollama. The tests that need an answer from Ollama replace it with a made-up one;
  - Streamlit's server.address is 127.0.0.1, as apps/launch.py always sets it. The pages refuse
    to draw anything when it is unset or not a loopback address and no password is set
    (apps/login.py), so the page tests need it like a real start has it.
"""

import os

import pytest
from streamlit import config

for name in [name for name in os.environ if name.upper().startswith("CEVA_")]:
    del os.environ[name]
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
os.environ.pop("VLLM_URL", None)  # the default 127.0.0.1:8000, whatever this laptop has set
config.set_option("server.address", "127.0.0.1")


@pytest.fixture
def keep_process_state(monkeypatch):
    """Put back what a read through the TOPdesk API changes for the whole process.

    The API read sets the text mode (pipeline.TEXT_MODE and CEVA_TEXT_MODE) and installs a
    no-proxy opener for Ollama; without this the next test would start in 'live' mode.
    """
    import urllib.request

    from ceva_helper.core import pipeline

    monkeypatch.setattr(pipeline, "TEXT_MODE", pipeline.TEXT_MODE)
    monkeypatch.setattr(urllib.request, "_opener", urllib.request._opener)
    monkeypatch.setenv("CEVA_TEXT_MODE", os.environ.get("CEVA_TEXT_MODE", "export"))
    monkeypatch.delenv("CEVA_TEXT_MODE")  # setenv first, so monkeypatch puts the old state back


CATS = ["1. Voorraadcheck", "2. Receiving", "3. Outbound"]


@pytest.fixture
def weekly_tickets():
    """A function that makes labels-only API tickets, a few per day from a Monday on."""
    import numpy as np
    import pandas as pd

    def make(days=42, per_day=4, start="2026-07-06"):  # 2026-07-06 is a Monday
        rng = np.random.default_rng(0)
        rows = []
        for d in pd.date_range(start, periods=days):
            for _ in range(per_day):
                cat = CATS[rng.integers(3)]
                right = rng.random() < 0.9
                rows.append(
                    {
                        "created": str(d.date()),
                        "truth_category": cat,
                        "truth_subcategory": "Sub " + cat[:1],
                        "pred_category": (cat if right else CATS[0])
                        if rng.random() < 0.8
                        else None,
                        "pred_subcategory": None,
                    }
                )
        return pd.DataFrame(rows).astype("string")

    return make
