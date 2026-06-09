# Base image digest pinned in versions.env (PYTHON_BASE) and ARG default for Jenkins Kaniko.
ARG PYTHON_BASE=python@sha256:e4fa1f978c539608a10cdf74700ac32a3f719dfc6e8b6b6001da82deb36302a2
FROM ${PYTHON_BASE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_SERVER_PORT=8002 \
    SEARCH_STACKS_PATH=/app/models/search_stacks.json

WORKDIR /app

RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get purge -y --auto-remove \
        python3.11 python3.11-minimal libpython3.11-minimal libpython3.11-stdlib \
        python3 python3-minimal libpython3-stdlib python3-pkg-resources \
    && rm -rf /var/lib/apt/lists/*

COPY docker/model-server/requirements-gpu.lock ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --require-hashes --only-binary :all: -r requirements.txt

COPY docker/model-server/app.py ./app.py
COPY models/search_stacks.json ./models/search_stacks.json
COPY models/servers.json ./models/servers.json
EXPOSE 8002
CMD ["python", "app.py"]
