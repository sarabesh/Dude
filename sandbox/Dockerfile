FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/* \
 && git config --system --add safe.directory /work \
 && useradd --uid 1000 --create-home agent

ENV HOME=/tmp \
    UV_PROJECT_ENVIRONMENT=/tmp/venv \
    UV_CACHE_DIR=/tmp/uv-cache \
    UV_PYTHON_PREFERENCE=only-system \
    UV_LINK_MODE=copy \
    GIT_TERMINAL_PROMPT=0

USER agent
WORKDIR /work
CMD ["sleep", "infinity"]
