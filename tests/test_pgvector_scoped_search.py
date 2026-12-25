"""pgvector ingest must be visible to readiness checks and scoped search."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from local_rag.index.types import KBStatus, SearchResult
from local_rag.retrieval import RetrievalOutcome
from local_rag.workspace.scoped_search import execute_scoped_search


class _MemoryPgVector:
    def __init__(self) -> None:
        self.rows: list[dict] = []
        self._collection = "rag_studio_demo_kb"

    def is_ready(self) -> bool:
        return True

    def count(self, *, org_id: str | None = None) -> int:
        return len(self.rows)

    def upsert_batch(self, ids, documents, metadatas) -> None:
        for chunk_id, document, metadata in zip(ids, documents, metadatas):
            self.rows.append({"id": chunk_id, "document": document, "metadata": metadata})


def _manifest() -> SimpleNamespace:
    index = {"backend": "pgvector", "collection": "rag_studio_demo_kb"}
    return SimpleNamespace(
        project_id="demo-lib",
        index=index,
        to_dict=lambda: {"project_id": "demo-lib", "index": index},
    )


def test_pgvector_status_does_not_read_chroma(monkeypatch) -> None:
    import importlib

    search = importlib.import_module("local_rag.vectorstore.search")

    store = _MemoryPgVector()
    store.upsert_batch(
        ["chunk-1"],
        ["Lumen Arc warranty lasts 24 months."],
        [{"source": "lumen-product-guide.md", "org_id": "rag-studio-demo"}],
    )
    from local_rag.index.registry import reset_index_backend

    reset_index_backend()
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "pgvector")
    monkeypatch.setattr(search, "_active_backend", lambda: "pgvector")
    monkeypatch.setattr(
        "local_rag.index.runtime_status.active_backend_name",
        lambda: "pgvector",
    )
    monkeypatch.setattr(
        "local_rag.index.registry.resolve_backend_name",
        lambda _index=None: "pgvector",
    )
    monkeypatch.setattr(
        "local_rag.index.dense.pgvector_store.PgVectorDenseStore.from_runtime_config",
        lambda catalog_row=None: store,
    )
    monkeypatch.setattr("local_rag.org.context.get_active_org_id", lambda: "rag-studio-demo")
    monkeypatch.setattr(
        "local_rag.index.dense.source_listing.dense_source_files",
        lambda *_args, **_kwargs: ["lumen-product-guide.md"],
    )
    monkeypatch.setattr(
        "local_rag.vectorstore.cache.get_db",
        lambda: (_ for _ in ()).throw(AssertionError("chroma binding must not be used")),
    )

    assert search.load() is True
    assert search.is_ready() is True
    status = search.status()
    assert status.chunk_count == 1
    assert status.source_files == ["lumen-product-guide.md"]
    assert status.db_path == "postgres"


def test_pgvector_ingest_is_found_by_scoped_search(monkeypatch) -> None:
    store = _MemoryPgVector()
    store.upsert_batch(
        ["chunk-1"],
        ["Lumen Arc warranty lasts 24 months."],
        [{"source": "lumen-product-guide.md", "org_id": "rag-studio-demo"}],
    )
    manifest = _manifest()
    hit = SearchResult(
        document="Lumen Arc warranty lasts 24 months.",
        source="lumen-product-guide.md",
        doc_type="md",
        page=1,
        vector_score=0.91,
        rerank_score=0.91,
        chunk_id="chunk-1",
    )
    status = KBStatus(
        ready=True,
        chunk_count=store.count(),
        source_files=["lumen-product-guide.md"],
        embedding_model="BAAI/bge-small-en-v1.5",
        db_path="postgres",
        collection_name="rag_studio_demo_kb",
    )

    monkeypatch.setattr("local_rag.workspace.scoped_search.load_manifest", lambda _pid: manifest)
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.resolve_project_org_context",
        lambda _pid: ("rag-studio-demo", "node-1"),
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.filter_project_ids_for_org",
        lambda _org, ids: ids,
    )
    monkeypatch.setattr(
        "local_rag.org.runtime.manifest_with_resolved_index",
        lambda loaded, _org: loaded,
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.RuntimeSnapshot.from_manifest",
        lambda _manifest: SimpleNamespace(),
    )
    monkeypatch.setattr("local_rag.vectorstore.load", lambda: status.ready)
    monkeypatch.setattr("local_rag.vectorstore.is_ready", lambda: status.ready)
    monkeypatch.setattr("local_rag.vectorstore.status", lambda: status)
    monkeypatch.setattr(
        "local_rag.vectorstore.sync_vectorstore_if_kb_rebuilt_externally",
        lambda: True,
    )
    monkeypatch.setattr(
        "local_rag.workspace.scoped_search.RAGContext.for_snapshot",
        lambda *_args, **_kwargs: SimpleNamespace(),
    )
    monkeypatch.setattr(
        "local_rag.retrieval.http_audit.audit_retrieval_outcome",
        lambda **_kwargs: None,
    )

    def _retrieve(**_kwargs):
        if status.chunk_count == 0:
            raise AssertionError("scoped search treated a populated pgvector store as empty")
        from local_rag.retrieval import RetrievalMetadata

        return RetrievalOutcome(
            status="ok",
            message="",
            results=[hit],
            metadata=RetrievalMetadata(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, False),
        )

    monkeypatch.setattr("local_rag.workspace.scoped_search.execute_retrieval", _retrieve)

    with patch(
        "local_rag.workspace.scoped_search._org_id_for_project_ids",
        return_value="rag-studio-demo",
    ):
        outcome = execute_scoped_search(
            ["demo-lib"],
            query="How long is the Lumen Arc warranty?",
            max_results=5,
        )

    assert outcome.status == "ok"
    assert outcome.hits
    assert outcome.hits[0].result.source == "lumen-product-guide.md"
    assert "24 months" in outcome.hits[0].result.document
