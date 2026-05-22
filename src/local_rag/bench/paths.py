"""Isolated vector DB paths for the optimization bench playground."""

from __future__ import annotations

from pathlib import Path

from local_rag.config import PROJECT_ROOT

BENCH_VECTOR_DB_REL = "vector_db/_bench"
BENCH_COLLECTION_NAME = "bench_playground_kb"
BENCH_KNOWLEDGE_BASE_REL = "vector_db/_bench/corpus"
BENCH_UPLOADS_REL = "vector_db/_bench/uploads"


def bench_vector_db_path() -> Path:
    return PROJECT_ROOT / BENCH_VECTOR_DB_REL


def bench_uploads_path() -> Path:
    path = PROJECT_ROOT / BENCH_UPLOADS_REL
    path.mkdir(parents=True, exist_ok=True)
    return path


def bench_env_overrides() -> dict[str, str]:
    """Path/collection overrides when bench runtime context is active."""
    return {
        "VECTOR_DB_PATH": BENCH_VECTOR_DB_REL,
        "COLLECTION_NAME": BENCH_COLLECTION_NAME,
        "KNOWLEDGE_BASE_PATH": BENCH_KNOWLEDGE_BASE_REL,
    }
