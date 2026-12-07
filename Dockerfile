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

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_HTTP_TIMEOUT=120 \
    UV_HTTP_RETRIES=10 \
    PYTHONUNBUFFERED=1

# A build on a server can hit a short DNS or network failure ("dns error ... Try again") while
# it downloads the packages. Each uv sync below is tried up to 5 times, 15 seconds apart, and the
# build still stops if all 5 fail. A proxy needs no setting here: Docker passes the HTTP_PROXY,
# HTTPS_PROXY and NO_PROXY build arguments on to the build steps by itself.

WORKDIR /app

# 1. the packages first (cached while pyproject.toml and uv.lock do not change)
COPY pyproject.toml uv.lock README.md ./
RUN n=0; \
    until uv sync --frozen --no-dev --no-install-project; do \
      n=$((n+1)); \
      if [ "$n" -ge 5 ]; then exit 1; fi; \
      echo "uv sync failed, trying again ($((n+1)) of 5) in 15 s"; sleep 15; \
    done

# 2. then the helper itself
COPY src ./src
COPY research ./research
RUN n=0; \
    until uv sync --frozen --no-dev; do \
      n=$((n+1)); \
      if [ "$n" -ge 5 ]; then exit 1; fi; \
      echo "uv sync failed, trying again ($((n+1)) of 5) in 15 s"; sleep 15; \
    done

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
