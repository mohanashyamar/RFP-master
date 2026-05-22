"""Bench playground — isolated index and runtime context."""

from local_rag.bench.context import (
    bench_runtime_context,
    bench_vectorstore_context,
    is_bench_runtime,
)
from local_rag.bench.paths import (
    BENCH_COLLECTION_NAME,
    BENCH_VECTOR_DB_REL,
    bench_env_overrides,
    bench_uploads_path,
    bench_vector_db_path,
)

__all__ = [
    "BENCH_COLLECTION_NAME",
    "BENCH_VECTOR_DB_REL",
    "bench_env_overrides",
    "bench_runtime_context",
    "bench_vectorstore_context",
    "bench_uploads_path",
    "bench_vector_db_path",
    "is_bench_runtime",
]
