"""Index backend registry."""

from local_rag.index.registry import get_index_backend, resolve_backend_name


def test_resolve_chroma_default() -> None:
    assert resolve_backend_name(None) == "chroma"
    assert resolve_backend_name({"backend": "chroma"}) == "chroma"


def test_chroma_backend_loads() -> None:
    backend = get_index_backend({"backend": "chroma"})
    assert backend.is_ready() or backend.load() is not None
