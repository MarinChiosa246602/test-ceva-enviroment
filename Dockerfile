# syntax=docker/dockerfile:1
#
# CEVA ticket helper: the agent card (Streamlit) in a container.
#
# Build:
#   docker build -t ceva-helper .
#
# Run. Publish the port on the HOST's loopback only (127.0.0.1), as in this command:
#   docker run --rm -p 127.0.0.1:8501:8501 -v ceva-data:/data ceva-helper
# then open http://127.0.0.1:8501. Never use plain "-p 8501:8501": the page has no sign-in and shows
# ticket text, so that would open it to the whole network. The project promise "this machine only"
# (docs/handover/2_Environment_and_requirements.md, "Ports") is kept at the host side, see below.
#
# The data folder is /data inside the container (CEVA_DATA_DIR). It is a volume, never part of the
# image. Run the other commands in the same volume, for example (order as in
# docs/handover/3_How_to_run_it_yourself.md, sections 4 and 7):
#   docker run --rm -v ceva-data:/data ceva-helper ceva-made-up-data --out /data
#   docker run --rm -v ceva-data:/data ceva-helper ceva-build
#   docker run --rm -v ceva-data:/data ceva-helper ceva-train --words-only
# The read-only TOPdesk test types a hidden token, so it needs a terminal:
#   docker run --rm -it ceva-helper ceva-topdesk-test --help
# The other page: docker run ... ceva-helper streamlit run /app/src/ceva_helper/apps/topdesk_page.py \
#     --server.address 0.0.0.0 --server.port 8501   (plus the two flags of the CMD below)
#
# Ollama (meaning model bge-m3, draft model) is NOT reachable from this container, on purpose:
# settings.local_ollama_only() refuses any OLLAMA_URL that is not 127.0.0.1, localhost or ::1, so
# the page switches both off and the rules and the words model keep working. Do not loosen that
# guard. To use Ollama, it has to share the container's own loopback (for example a compose
# sidecar with network_mode: "service:ollama"); that is not set up here.
#
# Client data: the build context is a whitelist (.dockerignore). The filled supplier list
# (src/ceva_helper/lists/suppliers.py) is left out of the image. Put the supplier file in the
# volume instead and set CEVA_SUPPLIER_FILE, e.g.:
#   docker run ... -e CEVA_SUPPLIER_FILE="/data/03 Reference/Suppliers V2.xlsx" ceva-helper
#
# Untested: this file was written without a running Docker daemon, so it has not been built yet.

ARG PYTHON_IMAGE=python:3.12-slim

# ---------------------------------------------------------------------------
# Build stage: install the locked runtime packages and the helper into /app/.venv
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS build

# the same uv version as the handover package (docs/decisions/0005-package-version-policy.md)
COPY --from=ghcr.io/astral-sh/uv:0.11.17 /uv /uvx /bin/

# never download a Python: the base image's 3.12 is the one (pyproject: >=3.12,<3.13)
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

WORKDIR /app

# Layer 1: the packages only. README.md must be here: pyproject.toml has readme = "README.md",
# and the uv build backend stops without it.
COPY pyproject.toml uv.lock README.md .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

# Layer 2: the helper itself. It is installed editable (uv's default), so the code stays in
# /app/src and settings.project_dir() finds /app/pyproject.toml above it.
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# ---------------------------------------------------------------------------
# Runtime stage: same base image (the venv's python lives at the same path), no uv, no root
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE}

RUN groupadd --system --gid 10001 ceva \
    && useradd --system --uid 10001 --gid ceva --create-home --home-dir /home/ceva ceva \
    && mkdir /data \
    && chown ceva:ceva /data

# The code is owned by root and read-only for the ceva user; only /data and the home folder can be
# written to. The pyproject.toml, uv.lock and README.md come along on purpose: the helper and
# ceva-check-setup look for pyproject.toml above the code.
COPY --from=build /app /app

ENV PATH="/app/.venv/bin:${PATH}" \
    CEVA_DATA_DIR=/data \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_HEADLESS=true

WORKDIR /app
USER ceva
VOLUME /data
EXPOSE 8501

# Streamlit's own health endpoint; the slim image has no curl, so use Python.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]

# Streamlit is started directly, not with ceva-app. launch.py hard-codes --server.address 127.0.0.1
# (and refuses any other value), but inside a container a loopback bind cannot be reached through
# a published port. So the page listens on 0.0.0.0 INSIDE the container only, and "this machine
# only" is enforced outside, by publishing as -p 127.0.0.1:8501:8501. The other two safe options
# of launch.py (no usage statistics, headless) are kept.
CMD ["streamlit", "run", "/app/src/ceva_helper/apps/agent_card.py", \
     "--server.address", "0.0.0.0", \
     "--server.port", "8501", \
     "--browser.gatherUsageStats", "false", \
     "--server.headless", "true"]
