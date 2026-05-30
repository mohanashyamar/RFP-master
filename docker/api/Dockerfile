# SmartD / RFP Knowledge Base — API (CPU by default; GPU lock for model servers)
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOCAL_RAG_DEV_MODE=0 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
        git \
        gosu \
    && rm -rf /var/lib/apt/lists/*

ARG INFERENCE_MODE=cpu
# CPU API/worker (RaaS): INFERENCE_MODE=cpu — no torch/CUDA in image.
# Legacy colocated GPU: INFERENCE_MODE=gpu

COPY docker/api/requirements-${INFERENCE_MODE}.lock ./requirements.txt

RUN --mount=type=cache,target=/root/.cache/pip \
    if [ "$INFERENCE_MODE" = "cpu" ]; then \
      pip install -r requirements.txt; \
    else \
      pip install --require-hashes --only-binary :all: -r requirements.txt; \
    fi

ENV PYTHONPATH=/app/src

COPY src ./src
COPY api ./api
COPY apps ./apps
COPY services ./services
COPY config ./config
COPY templates ./templates
COPY models ./models

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/.cache/huggingface \
    && chown -R appuser:appuser /app

COPY docker/api/entrypoint.sh /entrypoint.sh
COPY docker/api/run-api-mcp.sh /app/docker/api/run-api-mcp.sh
COPY docker/api/run-api-mcp-dev.sh /app/docker/api/run-api-mcp-dev.sh
RUN chmod +x /entrypoint.sh /app/docker/api/run-api-mcp.sh /app/docker/api/run-api-mcp-dev.sh

EXPOSE 8000 8081

HEALTHCHECK --interval=30s --timeout=10s --start-period=120s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
