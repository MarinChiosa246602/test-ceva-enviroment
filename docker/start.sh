#!/bin/sh
# Start command of the image: Ollama (only when CEVA_OLLAMA_MODEL is set), then the page.
#
# Ollama runs INSIDE this container and listens on 127.0.0.1 only (OLLAMA_HOST in the Dockerfile),
# so the email text of a ticket never leaves the container: the helper itself refuses any other
# address (core/settings.py, local_ollama_only). The model is fetched in the background, so the
# page starts at once; the draft button appears when the model is there (first start: a few GB).
#
# Usage (see docker-compose.yml):  start.sh <the command that starts the page>
set -eu

if [ -n "${CEVA_OLLAMA_MODEL:-}" ]; then
    ollama serve > /tmp/ollama-serve.log 2>&1 &
    (
        # wait until the server answers, then fetch the model (a no-op when it is already in /models)
        for _ in $(seq 1 120); do
            ollama list > /dev/null 2>&1 && break
            sleep 1
        done
        ollama pull "$CEVA_OLLAMA_MODEL" > /tmp/ollama-pull.log 2>&1 || echo "model pull failed" >> /tmp/ollama-pull.log
    ) &
fi

exec "$@"
