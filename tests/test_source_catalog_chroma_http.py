"""Source catalog Chroma HTTP (RaaS) wiring."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from local_rag.index.source_catalog import chroma_indexed_sources, project_indexed_sources
from local_rag.org.chroma_migrate import org_collection_legacy_candidates


def test_org_collection_legacy_candidates_includes_global_name() -> None:
    names = org_collection_legacy_candidates("org-a")
    assert "smartd_kb" in names
    assert "kb" in names


def test_chroma_indexed_sources_http_uses_tenant_database(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    coll = MagicMock()
    coll.count.return_value = 1
    coll.get.return_value = {
        "metadatas": [{"source": "doc.pdf", "doc_hash": "abc"}],
    }
    client = MagicMock()
    client.get_collection.return_value = coll

    with patch(
        "local_rag.vectorstore.chroma_client.create_chroma_client",
        return_value=client,
    ) as create_client:
        sources, hashes = chroma_indexed_sources(
            Path("/ignored"),
            "proposals_kb",
            tenant="test",
            database="test_db",
        )
    create_client.assert_called_once_with(tenant="test", database="test_db")
    assert "doc.pdf" in sources
    assert "abc" in hashes


def test_project_indexed_sources_passes_index_tenant_database(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    index_block = {
        "path": "projects/_workspace/orgs/test/vector_db",
        "collection": "proposals_kb",
        "tenant": "test",
        "database": "test_db",
    }
    with (
        patch("local_rag.project.loader.load_manifest", return_value=MagicMock(index={})),
        patch(
            "local_rag.org.storage.resolve_vector_index_for_project",
            return_value=index_block,
        ),
        patch(
            "local_rag.org.storage.resolve_project_org_context",
            return_value=("test", "node-1"),
        ),
        patch(
            "local_rag.index.source_catalog.chroma_indexed_sources",
            return_value=({}, set()),
        ) as chroma_sources,
    ):
        project_indexed_sources("proposals")
    chroma_sources.assert_called_once()
    _args, kwargs = chroma_sources.call_args
    assert kwargs.get("tenant") == "test"
    assert kwargs.get("database") == "test_db"
    assert "proposals_kb" in _args[1]
