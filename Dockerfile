# The CEVA ticket helper dashboard (ceva-app), as a container image for the server's platform.
#
# The "Build Image" workflow (.github/workflows/build-image.yml) builds this file and pushes the
# image to ghcr.io; the platform pulls it from there (it cannot use an image built on its own).
#
# Settings, all through environment variables of the stack (see docker-compose.yml):
#   CEVA_SERVER_ADDRESS  where the page listens. Default 127.0.0.1 ("only inside this container",
#                        so nothing outside can open it). On the platform: 0.0.0.0.
#   CEVA_APP_PASSWORD    the password of the page. REQUIRED when the address is not 127.0.0.1: the
#                        page shows CEVA ticket text, and without a password it does not start.
#                        Set it in the platform (Portainer), never in this repository.
#
# Try it on your own machine before you deploy:
#   docker run --rm -p 8501:8501 -e CEVA_SERVER_ADDRESS=0.0.0.0 -e CEVA_APP_PASSWORD=choose-one <image>
# (the image's own start command is used), then open http://localhost:8501 and log in with that password.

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
# the evaluation dashboard (research/evaluation/eval_dashboard.py) reads this one file at run time
COPY docs/dashboard/chart-notes.md ./docs/dashboard/chart-notes.md
RUN uv sync --frozen --no-dev

# A user without rights: the app only needs to read /app and to write in /tmp.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin ceva
USER ceva

ENV PATH="/app/.venv/bin:$PATH" \
    HOME=/tmp \
    CEVA_DATA_DIR=/data

EXPOSE 8501

# The check runs inside the container, so 127.0.0.1 works for every CEVA_SERVER_ADDRESS.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]

CMD ["ceva-app", "--server.port", "8501"]
