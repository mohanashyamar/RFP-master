"""Process-wide active RAGContext for strangler shims."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from local_rag.core.context import RAGContext

_active_lock = threading.RLock()
_active: RAGContext | None = None


def set_active_context(ctx: RAGContext | None) -> None:
    global _active
    with _active_lock:
        _active = ctx
    if ctx is not None:
        from local_rag.core.config_builder import activate_context_config
        activate_context_config(ctx)


def get_active_context() -> RAGContext:
    with _active_lock:
        if _active is not None:
            return _active
    from local_rag.core.context_builder import RAGContextBuilder
    from local_rag.core.config_builder import get_active_rag_config
    ctx = RAGContextBuilder.from_config(get_active_rag_config())
    set_active_context(ctx)
    return ctx


def clear_active_context() -> None:
    set_active_context(None)
