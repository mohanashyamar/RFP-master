"""Multi-tenant isolation tests for PgVectorDenseStore."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from local_rag.index.dense.pgvector_store import PgVectorDenseStore
from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.org.isolation import OrgIsolationError


def _make_store() -> PgVectorDenseStore:
    return PgVectorDenseStore(
        table="kb_chunks",
        collection="shared_kb",
        embedding_model="test-model",
    )


def _mock_connection(execute_results: list | None = None):
    conn = MagicMock()
    if execute_results is not None:
        conn.execute.side_effect = execute_results
    else:
        conn.execute.return_value.fetchall.return_value = []
        conn.execute.return_value.fetchone.return_value = (0,)
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    return cm, conn


def test_count_sql_scopes_org_id():
    store = _make_store()
    cm, conn = _mock_connection()
    token = set_active_org_id("org-a")
    try:
        with patch.object(store, "_connection", return_value=cm, autospec=True):
            store.count(org_id="org-a")
    finally:
        reset_active_org_id(token)
    sql = conn.execute.call_args[0][0]
    params = conn.execute.call_args[0][1]
    assert "org_id = %s" in sql
    assert params == ("shared_kb", "org-a")


def test_delete_by_source_sql_scopes_org_id():
    store = _make_store()
    cm, conn = _mock_connection()
    with patch.object(store, "_connection", return_value=cm, autospec=True):
        deleted = store.delete_by_source("report.pdf", org_id="org-a")
    assert deleted == 0
    sql = conn.execute.call_args[0][0]
    params = conn.execute.call_args[0][1]
    assert "org_id = %s" in sql
    assert params == ("shared_kb", "org-a", "report.pdf")


def test_query_by_text_sql_scopes_org_id_even_without_filter_org():
    store = _make_store()
    cm, conn = _mock_connection()
    mock_provider = MagicMock()
    mock_provider.embed_query.return_value = [0.1, 0.2, 0.3]
    with patch.object(store, "_connection", return_value=cm, autospec=True):
        with patch.object(store, "_embedding_provider", return_value=mock_provider, autospec=True):
            store.query_by_text("hello", 5, filters=None, org_id="org-a")
    sql = conn.execute.call_args[0][0]
    params = conn.execute.call_args[0][1]
    assert "c.org_id = %s" in sql
    assert "org-a" in params


def test_delete_by_source_does_not_accept_blank_org_id():
    store = _make_store()
    with pytest.raises(OrgIsolationError):
        store.delete_by_source("report.pdf", org_id="")


def test_upsert_batch_writes_embedding_dim_and_ensures_hnsw():
    store = _make_store()
    conn = MagicMock()
    conn.commit = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    mock_provider = MagicMock()
    mock_provider.embed_documents.return_value = [[0.1] * 384]
    with patch.object(store, "_connection", return_value=cm, autospec=True):
        with patch.object(store, "_embedding_provider", return_value=mock_provider, autospec=True):
            with patch(
                "local_rag.index.dense.pgvector_hnsw.ensure_hnsw_index_for_slice"
            , autospec=True) as ensure_mock:
                with patch(
                    "local_rag.runtime_config.access.active_rag_config"
                , autospec=True) as cfg_mock:
                    cfg_mock.return_value.models.embedding_model = "test-model"
                    store.upsert_batch(
                        ids=["chunk-1"],
                        documents=["hello"],
                        metadatas=[{"org_id": "org-a", "project_id": "p1"}],
                    )
    insert_sql = conn.execute.call_args[0][0]
    insert_params = conn.execute.call_args[0][1]
    assert "embedding_dim" in insert_sql
    assert insert_params[-1] == 384
    ensure_mock.assert_called_once_with(
        table="kb_chunks",
        collection="shared_kb",
        org_id="org-a",
        embedding_dim=384,
        embedding_model="test-model",
    )


def test_org_b_chunks_untouched_when_org_a_deletes_shared_source():
    """Simulate org-a delete: SQL must bind org-a, not org-b."""
    store = _make_store()
    captured: list[tuple] = []

    def _capture_execute(sql, params):
        captured.append((sql, params))
        result = MagicMock()
        result.fetchone.return_value = (1,)
        return result

    conn = MagicMock()
    conn.execute.side_effect = _capture_execute
    conn.commit = MagicMock()
    cm = MagicMock()
    cm.__enter__.return_value = conn
    cm.__exit__.return_value = None
    with patch.object(store, "_connection", return_value=cm, autospec=True):
        deleted = store.delete_by_source("/reports/annual.pdf", org_id="org-a")
    assert deleted == 1
    _sql, params = captured[0]
    assert params[1] == "org-a"
    assert params[2] == "/reports/annual.pdf"
