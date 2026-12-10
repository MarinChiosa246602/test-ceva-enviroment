"""Shared set-up for the research tests: the same settings on every laptop, and no Ollama.

The same as tests/conftest.py, so these tests also run alone (uv run pytest research/tests):
every CEVA_* environment variable of this laptop is removed before anything imports ceva_helper,
and OLLAMA_URL points at a closed port on this laptop (127.0.0.1:9), so no test reaches a model.
"""

import os

for name in [name for name in os.environ if name.upper().startswith("CEVA_")]:
    del os.environ[name]
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
os.environ.pop("VLLM_URL", None)  # the default 127.0.0.1:8000, as in tests/conftest.py
