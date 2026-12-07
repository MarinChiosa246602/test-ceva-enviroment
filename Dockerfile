# The CEVA ticket helper dashboard (ceva-app), for a Linux Docker host (for example Portainer).
#
# The page keeps its safety rule: it listens on 127.0.0.1 only (apps/launch.py refuses any other
# address). Inside the container that is the loopback of the container, so docker-compose.yml
# runs the container on the host's network (network_mode: host). The page is then reachable on
# the SERVER's own 127.0.0.1:8501 only, and you open it with an SSH tunnel:
#     ssh -L 8501:127.0.0.1:8501 <user>@<server>     then     http://localhost:8501
# No port is published, so nothing is exposed to the network.

FROM python:3.12-slim-bookworm

# uv installs the exact versions of uv.lock (the same tool and lock file as the team uses).
COPY --from=ghcr.io/astral-sh/uv:0.11.17 /uv /usr/local/bin/uv

# No UV_COMPILE_BYTECODE: it starts one compile worker per CPU core, and on the server that ran
# into the limit of open files ("No file descriptors available", os error 24). The container
# is read-only at run time anyway, so compiled files could not be saved there.
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1. the packages first (cached while pyproject.toml and uv.lock do not change)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# 2. then the helper itself
COPY src ./src
COPY research ./research
RUN uv sync --frozen --no-dev

# A user without rights: the app only needs to read /app and to write in /tmp.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin ceva
USER ceva

ENV PATH="/app/.venv/bin:$PATH" \
    HOME=/tmp \
    CEVA_DATA_DIR=/data

# ceva-app starts Streamlit with --server.address 127.0.0.1, so the check runs inside the container.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]

CMD ["ceva-app", "--server.port", "8501"]
