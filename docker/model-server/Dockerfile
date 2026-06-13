# Base image digest pinned in versions.env (PYTHON_BASE) and ARG default for Jenkins Kaniko.

ARG PYTHON_BASE=cgr.dev/chainguard/python:latest-dev@sha256:d45c16a1807036a402f2101a1e82863468c923d85a2ed4817b2b12b2f0ee54dd

FROM ${PYTHON_BASE}



USER root



ENV PYTHONDONTWRITEBYTECODE=1 \

    PYTHONUNBUFFERED=1 \

    PIP_NO_CACHE_DIR=1 \

    MODEL_SERVER_PORT=8002 \

    SERVER_ID=bge \

    EMBEDDING_MODEL=BAAI/bge-m3 \

    RERANKER_MODEL=BAAI/bge-reranker-v2-m3



WORKDIR /app



COPY docker/model-server/requirements-gpu.lock ./requirements.txt

RUN --mount=type=cache,target=/root/.cache/pip \

    pip install --require-hashes --only-binary :all: -r requirements.txt



COPY docker/model-server/common.py ./common.py
COPY docker/model-server/catalog_download.py ./catalog_download.py
COPY docker/model-server/app.py ./app.py

RUN adduser -D -u 10001 -h /home/appuser -s /bin/sh appuser \
    && mkdir -p /models /models/.hf_cache /home/appuser \
    && chown -R 10001:10001 /app /models /home/appuser



USER 10001

EXPOSE 8002

CMD ["app.py"]

