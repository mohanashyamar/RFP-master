FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_FAMILY=jina \
    EMBEDDING_MODEL=jinaai/jina-embeddings-v3 \
    RERANKER_MODEL=jinaai/jina-reranker-v3 \
    MODEL_SERVER_PORT=8001

WORKDIR /app
COPY docker/model-server/requirements-gpu.lock ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt
COPY docker/model-server/app.py ./app.py
EXPOSE 8001
CMD ["python", "app.py"]
