#!/bin/sh
# Start command of the image: Ollama (only when CEVA_OLLAMA_MODEL is set), then the page.
#
# Ollama runs INSIDE this container and listens on 127.0.0.1 only (OLLAMA_HOST in the Dockerfile),
# so the email text of a ticket never leaves the container: the helper itself refuses any other
# address (core/settings.py, local_ollama_only). The model is fetched in the background, so the
# page starts at once; the draft button appears when the model is there (first start: a few GB).
#
# CEVA_OLLAMA_MODEL can hold several models, separated by commas or spaces: each one is fetched, one
# after the other (the draft buttons of the agent card use two).
#
# Usage (see docker-compose.yml):  start.sh <the command that starts the page>
set -eu

if [ -n "${CEVA_OLLAMA_MODEL:-}" ]; then
    # A volume that belongs to root is not writable for this user (a platform without fsGroup): then
    # the models go to /tmp/models and are fetched again after every restart. Said in the container log.
    if ! [ -w "${OLLAMA_MODELS:-/models}" ]; then
        echo "start.sh: ${OLLAMA_MODELS:-/models} is not writable for $(id -un); using /tmp/models (models are fetched again after a restart)"
        export OLLAMA_MODELS=/tmp/models
        mkdir -p "$OLLAMA_MODELS"
    fi
    ollama serve > /tmp/ollama-serve.log 2>&1 &
    (
        # wait until the server answers, then fetch the model (a no-op when it is already in /models)
        for _ in $(seq 1 120); do
            ollama list > /dev/null 2>&1 && break
            sleep 1
        done
        : > /tmp/ollama-pull.log
        for model in $(echo "$CEVA_OLLAMA_MODEL" | tr ',' ' '); do
            if ollama pull "$model" >> /tmp/ollama-pull.log 2>&1; then
                echo "start.sh: model ready: $model"
            else
                echo "start.sh: pull of $model FAILED (see /tmp/ollama-pull.log)"
            fi
        done
    ) &
fi

exec "$@"
