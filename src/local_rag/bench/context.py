"""Request-scoped bench playground runtime (isolated vector DB, no product manifest)."""

from __future__ import annotations

import contextvars
from contextlib import contextmanager
from typing import Iterator

_bench_runtime: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "bench_runtime",
    default=False,
)
_bench_runtime_depth: contextvars.ContextVar[int] = contextvars.ContextVar(
    "bench_runtime_depth",
    default=0,
)


def is_bench_runtime() -> bool:
    return _bench_runtime.get()


@contextmanager
def bench_runtime_context() -> Iterator[None]:
    """Bind API handlers to ``vector_db/_bench`` and skip product manifest paths."""
    from local_rag.logging_config import attach_bench_file_handler

    depth = _bench_runtime_depth.get()
    entering = depth == 0
    if entering:
        attach_bench_file_handler()
        _bench_runtime.set(True)
        from local_rag.runtime_config.resolver import reload_runtime_config
        reload_runtime_config()
    token = _bench_runtime_depth.set(depth + 1)
    try:
        yield
    finally:
        _bench_runtime_depth.reset(token)
        if entering:
            _bench_runtime.set(False)
            from local_rag.runtime_config.resolver import reload_runtime_config
            reload_runtime_config()


@contextmanager
def bench_vectorstore_context(*, phase: str = "bench") -> Iterator[None]:
    """
    Ensure config points at ``vector_db/_bench`` and the shared vectorstore is bound.

    Reuses the in-process embedding model when path/collection are unchanged (no 5–6s reload per poll).
    """
    from local_rag.logger import log_context

    with bench_runtime_context():
        from local_rag import vectorstore

        with log_context(phase=phase):
            from local_rag.index import operations as index_ops
            index_ops.reload_store()
        yield


def reset_bench_load_cache() -> None:
    """Force next bench_vectorstore_context to fully rebind (after clean / collection delete)."""
    from local_rag.index import operations as index_ops

    index_ops.reset_store_binding()
