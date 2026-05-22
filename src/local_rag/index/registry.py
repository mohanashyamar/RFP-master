"""Index backend factory — manifest-driven vector store selection."""

from __future__ import annotations

from typing import Any

from local_rag.index.backend import ChromaBm25Backend, IndexBackend

_BACKENDS: dict[str, type] = {
    "chroma": ChromaBm25Backend,
}


class QdrantBackend:
    """Placeholder until Qdrant IndexBackend is implemented."""

    def load(self) -> bool:
        return False

    def is_ready(self) -> bool:
        return False

    def status(self):
        from local_rag.index.types import KBStatus
        return KBStatus(ready=False, message="Qdrant not configured")

    def hybrid_search(self, query: str, *, top_n: int = 10, where: dict | None = None):
        raise RuntimeError("Qdrant backend is not available in this release.")


_BACKENDS["qdrant"] = QdrantBackend

_active_backend: IndexBackend | None = None
_active_name: str = "chroma"


def resolve_backend_name(index_config: dict[str, Any] | None) -> str:
    if not index_config:
        return "chroma"
    return str(index_config.get("backend", "chroma")).lower()


def get_index_backend(index_config: dict[str, Any] | None = None) -> IndexBackend:
    """Return singleton backend for the given manifest index config."""
    global _active_backend, _active_name
    name = resolve_backend_name(index_config)
    if _active_backend is not None and name == _active_name:
        return _active_backend
    cls = _BACKENDS.get(name)
    if cls is None:
        raise ValueError(f"Unsupported index backend: {name}")
    _active_name = name
    _active_backend = cls()
    return _active_backend


def reset_index_backend() -> None:
    global _active_backend, _active_name
    _active_backend = None
    _active_name = "chroma"
