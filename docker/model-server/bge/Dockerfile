# Jenkins bge component — combined embed + rerank on port 8002 (Kaniko: docker/model-server/bge/Dockerfile).
# Wolfi/Chainguard Python base — digest pinned in versions.env (PYTHON_BASE).
ARG PYTHON_BASE=cgr.dev/chainguard/python@sha256:d45c16a1807036a402f2101a1e82863468c923d85a2ed4817b2b12b2f0ee54dd
FROM ${PYTHON_BASE}

USER root

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MODEL_SERVER_PORT=8002 \
    MODEL_SERVER_BIND_HOST=0.0.0.0 \
    SERVER_ID=bge \
    EMBEDDING_MODEL=BAAI/bge-m3 \
    RERANKER_MODEL=BAAI/bge-reranker-v2-m3 \
    LOCAL_MODELS_DIR=/app/models/local \
    HF_HOME=/app/.cache/huggingface \
    TRANSFORMERS_CACHE=/app/.cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/app/.cache/huggingface

WORKDIR /app

ARG TORCH_VARIANT=cpu
COPY docker/model-server/requirements-gpu.lock ./requirements-gpu.lock
COPY docker/model-server/requirements-cpu.lock ./requirements-cpu.lock
RUN --mount=type=cache,target=/root/.cache/pip \
    if [ "$TORCH_VARIANT" = "gpu" ]; then \
        pip install --require-hashes --only-binary :all: -r requirements-gpu.lock; \
    else \
        pip install --require-hashes --only-binary :all: --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple -r requirements-cpu.lock; \
    fi

COPY docker/model-server/common.py ./common.py
COPY docker/model-server/catalog_paths.py ./catalog_paths.py
COPY docker/model-server/catalog_download.py ./catalog_download.py
COPY docker/model-server/app.py ./app.py

RUN adduser -D -u 10001 -h /home/appuser -s /bin/sh appuser \
    && mkdir -p /models /models/.hf_cache /home/appuser \
    && chown -R 10001:10001 /app /models /home/appuser

USER 10001
EXPOSE 8002
CMD ["app.py"]
