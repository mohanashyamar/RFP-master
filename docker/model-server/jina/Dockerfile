# Jenkins jina component — port 8001 (matches docker-compose model-server-jina profile).
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_SERVER_PORT=8001 \
    SEARCH_STACKS_PATH=/app/models/search_stacks.json

WORKDIR /app

RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*

COPY docker/model-server/requirements-gpu.lock ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --only-binary :all: -r requirements.txt

COPY docker/model-server/app.py ./app.py
COPY models/search_stacks.json ./models/search_stacks.json
COPY models/servers.json ./models/servers.json
EXPOSE 8001
CMD ["python", "app.py"]
