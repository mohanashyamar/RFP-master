FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_FAMILY=bge \
    EMBEDDING_MODEL=BAAI/bge-m3 \
    RERANKER_MODEL=BAAI/bge-reranker-v2-m3 \
    MODEL_SERVER_PORT=8002

WORKDIR /app
COPY docker/model-server/requirements-gpu.lock ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt
COPY docker/model-server/app.py ./app.py
EXPOSE 8002
CMD ["python", "app.py"]
