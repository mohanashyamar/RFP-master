"""Ingest Chroma open path must pass tenant/database under HTTP/RaaS."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch


def test_open_chroma_collection_uses_tenant_database_under_http(
    monkeypatch,
) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    cfg = MagicMock()
    cfg.active_vector_db_path.return_value = Path("/data/vector_db")
    cfg.active_collection_name.return_value = "rfp_kb"
    cfg.active_tenant.return_value = "org-a"
    cfg.active_database.return_value = "org-a_db"
    cfg.ingest.backfill_collection_embedding_model = False
    cfg.models.embedding_model = "BAAI/bge-m3"
    collection = MagicMock()
    collection.count.return_value = 0
    with (
        patch("local_rag.ingest.chroma_persist.active_rag_config", return_value=cfg),
        patch(
            "local_rag.vectorstore.chroma_client.open_chroma_for_index",
        ) as open_index,
        patch(
            "local_rag.ingest.chroma_persist.open_existing_collection",
            return_value=collection,
        ),
    ):
        from local_rag.ingest.chroma_persist import open_chroma_collection

        open_chroma_collection(
            clean_first=False,
            embedding_fn=MagicMock(),
            dry_run=False,
        )
    open_index.assert_called_once_with(
        path=cfg.active_vector_db_path.return_value,
        tenant="org-a",
        database="org-a_db",
    )
