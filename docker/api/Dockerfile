# SmartD API — CPU-only (inference runs on dedicated model-server containers)
# Base image digest is pinned in versions.env (PYTHON_BASE) and passed via --build-arg.
# docker compose and CI both source versions.env so PYTHON_BASE is always set.
ARG PYTHON_BASE=python@sha256:e4fa1f978c539608a10cdf74700ac32a3f719dfc6e8b6b6001da82deb36302a2
FROM ${PYTHON_BASE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends gosu \
    && apt-get purge -y --auto-remove \
        python3.11 python3.11-minimal libpython3.11-minimal libpython3.11-stdlib \
        python3 python3-minimal libpython3-stdlib python3-pkg-resources \
    && apt-get install -y --no-install-recommends supervisor \
    && rm -rf /var/lib/apt/lists/*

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

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/.cache/huggingface \
    && chown -R appuser:appuser /app

COPY docker/api/entrypoint.sh /entrypoint.sh
COPY docker/api/supervisord.conf /app/supervisord.conf
RUN chmod +x /entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/live', timeout=5)"

ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
