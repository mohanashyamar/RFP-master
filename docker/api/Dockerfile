# SmartD API — CPU-only (inference runs on dedicated model-server containers)
# Wolfi/Chainguard Python base — digest pinned in versions.env (PYTHON_BASE).
ARG PYTHON_BASE=cgr.dev/chainguard/python@sha256:d45c16a1807036a402f2101a1e82863468c923d85a2ed4817b2b12b2f0ee54dd
FROM ${PYTHON_BASE}

USER root

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

COPY docker/api/requirements-cpu.lock ./requirements.txt

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --require-hashes --only-binary :all: -r requirements.txt

ENV PYTHONPATH=/app/src

COPY src ./src
COPY api ./api
COPY apps ./apps
COPY services ./services
COPY config ./config
COPY templates ./templates
COPY models ./models
COPY scripts ./scripts
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY alembic_vector ./alembic_vector
COPY alembic_vector.ini ./alembic_vector.ini

RUN adduser -D -u 10001 -h /home/appuser -s /bin/sh appuser \
    && mkdir -p /app/.cache/huggingface /app/logs /home/appuser \
    && chown -R 10001:10001 /app /home/appuser

COPY docker/api/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD ["/usr/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/live', timeout=5)"]

USER 10001
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--timeout-graceful-shutdown", "25"]
