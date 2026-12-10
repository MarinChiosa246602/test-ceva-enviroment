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
#   CEVA_OLLAMA_MODEL    optional. One or more Ollama models (comma separated) to fetch and run INSIDE this
#                        container for the draft message, for example
#                        hf.co/mistralai/Ministral-3-8B-Instruct-2512-GGUF:Q4_K_M. Not set: no Ollama is
#                        started. On the platform the draft comes from the separate vLLM service
#                        (docker-compose.yml, decision 0011) and this is not set.
#
# Try it on your own machine before you deploy:
#   docker run --rm -p 8501:8501 -e CEVA_SERVER_ADDRESS=0.0.0.0 -e CEVA_APP_PASSWORD=choose-one <image>
# (the image's own start command is used), then open http://localhost:8501 and log in with that password.

# Stage 1: Ollama, CPU only. This is the way to run a draft model inside this container when no GPU
# service is there (decisions 0009 and 0010); the platform's GPU runs vLLM as a separate service
# instead (decision 0011), which does not use this Ollama. Pinned to one release and checked
# against its sha256 (the digest GitHub shows for that file). Only this stage downloads it, so the
# 1.7 GB archive is not a layer of the final image. The CUDA and ROCm libraries are cut out: this
# container never has a graphics card of its own, so they would never be used.
FROM python:3.12-slim-bookworm AS ollama
RUN apt-get update     && apt-get install -y --no-install-recommends zstd     && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:cd138f8e33433ad7d5c227859e7dc04f6333e69fb1ad1729da5d972602064d7b     https://github.com/ollama/ollama/releases/download/v0.40.21/ollama-linux-amd64.tar.zst /tmp/ollama.tar.zst
RUN mkdir /ollama-root     && tar --zstd -xf /tmp/ollama.tar.zst -C /ollama-root     && rm -rf /ollama-root/lib/ollama/cuda_* /ollama-root/lib/ollama/rocm /tmp/ollama.tar.zst     && test -x /ollama-root/bin/ollama

# Stage 2: the helper.
FROM python:3.12-slim-bookworm

# uv installs the exact versions of uv.lock (the same tool and lock file as the team uses).
COPY --from=ghcr.io/astral-sh/uv:0.11.17 /uv /usr/local/bin/uv

# No UV_COMPILE_BYTECODE: it starts one compile worker per CPU core, and on the server that ran
# into the limit of open files ("No file descriptors available", os error 24). The container
# is read-only at run time anyway, so compiled files could not be saved there.
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

# Ollama from stage 1 (bin/ollama and lib/ollama go to /usr). It only starts when CEVA_OLLAMA_MODEL
# is set (docker/start.sh); without it the image behaves as before.
COPY --from=ollama /ollama-root/ /usr/

WORKDIR /app

# 1. the packages first (cached while pyproject.toml and uv.lock do not change)
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# 2. then the helper itself
COPY src ./src
COPY research ./research
# the evaluation dashboard (research/evaluation/eval_dashboard.py) reads this one file at run time
COPY docs/dashboard/chart-notes.md ./docs/dashboard/chart-notes.md
COPY docker/start.sh ./docker/start.sh
RUN uv sync --frozen --no-dev && chmod 0755 /app/docker/start.sh

# A user without rights: the app only needs to read /app and to write in /tmp.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin ceva
# /models holds the Ollama model files. Mount a volume there, or the model is fetched again at every
# start. The folder belongs to ceva, so a new named volume is writable for that user.
RUN mkdir /models && chown ceva /models
USER ceva

# Ollama, when it is started (see docker/start.sh): 127.0.0.1 only, no cloud features, one model kept
# in memory (the first answer after a pause would otherwise wait for the model to load again).
ENV PATH="/app/.venv/bin:$PATH" \
    HOME=/tmp \
    CEVA_DATA_DIR=/data \
    OLLAMA_HOST=127.0.0.1:11434 \
    OLLAMA_MODELS=/models \
    OLLAMA_NO_CLOUD=1 \
    OLLAMA_KEEP_ALIVE=1h \
    OLLAMA_NUM_PARALLEL=1 \
    OLLAMA_MAX_LOADED_MODELS=1

EXPOSE 8501

# The check runs inside the container, so 127.0.0.1 works for every CEVA_SERVER_ADDRESS.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]

CMD ["/app/docker/start.sh", "ceva-app", "--server.port", "8501"]
