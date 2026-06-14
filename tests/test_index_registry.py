"""Index backend registry."""

from local_rag.index.registry import get_index_backend, resolve_backend_name


def test_resolve_pgvector_default(monkeypatch) -> None:
    monkeypatch.delenv("ACTIVE_VECTOR_BACKEND", raising=False)
    assert resolve_backend_name(None) == "pgvector"
    assert resolve_backend_name({}) == "pgvector"
    assert resolve_backend_name({"backend": "chroma"}) == "chroma"


def test_backend_fingerprint_includes_catalog_id(monkeypatch) -> None:
    from local_rag.index import registry

    class FakeRow:
        id = "cat-123"

    monkeypatch.setattr(
        "local_rag.db.vector_db_catalog_resolve.resolve_active_vector_db_config",
        lambda org_id=None: FakeRow(),
    )
    monkeypatch.setattr("local_rag.org.context.get_active_org_id", lambda: "")
    fp = registry._backend_fingerprint({"collection": "kb"}, "pgvector")
    assert "cat-123" in fp


def test_chroma_backend_loads() -> None:
    backend = get_index_backend({"backend": "chroma"})
    assert backend.is_ready() or backend.load() is not None
