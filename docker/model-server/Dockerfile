# Base image: tag-only so each build pulls the latest patched Debian packages.
# Digest is tracked in versions.env (PYTHON_BASE) for audit purposes.
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_SERVER_PORT=8002 \
    SEARCH_STACKS_PATH=/app/models/search_stacks.json

WORKDIR /app

RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*

COPY docker/model-server/requirements-gpu.lock ./requirements.txt
# GPU wheel hashes vary by CUDA version — use version-pinned install without hash verification.
# The API container uses --require-hashes for strict security; the model-server trades
# that strictness for GPU compatibility (triton wheels change per CUDA driver version).
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --only-binary :all: -r requirements.txt

COPY docker/model-server/app.py ./app.py
COPY models/search_stacks.json ./models/search_stacks.json
COPY models/servers.json ./models/servers.json
EXPOSE 8002
CMD ["python", "app.py"]
