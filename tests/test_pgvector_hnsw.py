"""Unit tests for lazy partial pgvector HNSW index lifecycle."""

from __future__ import annotations

from itertools import chain, repeat
from unittest.mock import MagicMock, call

import pytest

from local_rag.index.dense.pgvector_hnsw import (
    ensure_hnsw_index,
    index_name_for,
)


def _mock_conn(*fetchone_values):
    conn = MagicMock()
    conn.execute.return_value.fetchone.side_effect = chain(
        fetchone_values,
        repeat(None),
    )
    return conn


def test_index_name_for_is_stable_and_short():
    first = index_name_for("shared_kb", "org-a", 384)
    second = index_name_for("shared_kb", "org-a", 384)
    different = index_name_for("shared_kb", "org-a", 768)
    assert first == second
    assert first.startswith("kb_hnsw_")
    assert len(first) <= 20
    assert different != first


def test_ensure_hnsw_index_skips_when_index_exists():
    conn = _mock_conn((1,), (1,))
    name = index_name_for("coll", "org-a", 512)
    result = ensure_hnsw_index(
        conn,
        table="kb_chunks",
        collection="coll",
        org_id="org-a",
        embedding_dim=512,
        embedding_model="test-model",
    )
    assert result == name
    create_calls = [
        c for c in conn.execute.call_args_list
        if "CREATE INDEX" in str(c.args[0])
    ]
    assert create_calls == []


def _execute_sql(call: call) -> str:
    return repr(call.args[0])


def test_ensure_hnsw_index_creates_partial_index():
    # pg_indexes miss, validation ok, registry exists (BUILDING + READY upserts)
    conn = _mock_conn(None, (0,), (1,), (1,))
    ensure_hnsw_index(
        conn,
        table="kb_chunks",
        collection="coll",
        org_id="org-a",
        embedding_dim=768,
        embedding_model="bge-small",
    )
    create_calls = [
        c for c in conn.execute.call_args_list
        if "CREATE INDEX" in _execute_sql(c)
    ]
    assert len(create_calls) == 1
    created_sql = _execute_sql(create_calls[0])
    assert "embedding_dim" in created_sql
    assert "embedding::vector" in created_sql
    assert index_name_for("coll", "org-a", 768) in created_sql


def test_ensure_hnsw_index_rejects_mixed_dimensions():
    conn = _mock_conn(None, (2,))
    with pytest.raises(ValueError, match="different embedding dimension"):
        ensure_hnsw_index(
            conn,
            table="kb_chunks",
            collection="coll",
            org_id="org-a",
            embedding_dim=384,
        )


def test_ensure_hnsw_index_idempotent_second_call():
    conn = _mock_conn(None, (0,), (1,), (1,), (1,), (1,))
    first = ensure_hnsw_index(
        conn,
        table="kb_chunks",
        collection="coll",
        org_id="org-a",
        embedding_dim=384,
    )
    second = ensure_hnsw_index(
        conn,
        table="kb_chunks",
        collection="coll",
        org_id="org-a",
        embedding_dim=384,
    )
    assert first == second
    create_calls = [
        c for c in conn.execute.call_args_list
        if "CREATE INDEX" in _execute_sql(c)
    ]
    assert len(create_calls) == 1
