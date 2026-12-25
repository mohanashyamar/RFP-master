"""Focused regression tests for Wave 2 (Sections 4 & 5) expert gap audit fixes."""

from __future__ import annotations

import asyncio
import io
import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Fix 1 [S4 Critical #5]: Cross-tenant Redis ingest reserve & cancel keys
# ---------------------------------------------------------------------------


def test_redis_reserve_and_cancel_keys_are_org_scoped() -> None:
    from api.jobs.ingest_queue_models import _cancel_key, _reserve_key

    assert _reserve_key("default", "org-a") != _reserve_key("default", "org-b")
    assert _cancel_key("default", "org-a") != _cancel_key("default", "org-b")
    assert "org-a" in _reserve_key("default", "org-a")
    assert "org-b" in _cancel_key("default", "org-b")


def test_org_a_cancel_does_not_cancel_org_b_same_namespace(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.jobs import ingest_queue

    fake_store: dict[str, str] = {}

    class _FakeRedis:
        def set(self, key: str, val: str, nx: bool = False, ex: int | None = None) -> bool:
            if nx and key in fake_store:
                return False
            fake_store[key] = str(val)
            return True

        def get(self, key: str) -> str | None:
            return fake_store.get(key)

        def delete(self, key: str) -> int:
            return 1 if fake_store.pop(key, None) is not None else 0

    fake = _FakeRedis()
    monkeypatch.setenv("REDIS_URL", "redis://fake:6379/0")
    monkeypatch.setattr(ingest_queue, "_redis_client", lambda: fake)

    ingest_queue.set_ingest_cancel_requested("default", org_id="org-a")
    assert ingest_queue.is_ingest_cancel_requested("default", org_id="org-a") is True
    assert ingest_queue.is_ingest_cancel_requested("default", org_id="org-b") is False

    ingest_queue.clear_ingest_cancel_requested("default", org_id="org-a")
    assert ingest_queue.is_ingest_cancel_requested("default", org_id="org-a") is False


# ---------------------------------------------------------------------------
# Fix 2 [S4 High]: Re-ingest atomicity on cancel/delete failure after add
# ---------------------------------------------------------------------------


def test_incremental_transaction_rolls_back_new_ids_on_cancel_after_add() -> None:
    from local_rag.ingest.cancel import IngestCancelled
    from local_rag.ingest.incremental_transaction import commit_incremental_writes

    deleted_batches: list[list[str]] = []

    class _FakeCollection:
        def delete(self, *, ids: list[str]) -> None:
            deleted_batches.append(list(ids))

    calls = {"count": 0}

    def _cancel_on_second_call() -> None:
        calls["count"] += 1
        if calls["count"] >= 2:
            raise IngestCancelled("user cancelled")

    with pytest.raises(IngestCancelled):
        commit_incremental_writes(
            _FakeCollection(),
            None,
            source_name="policy.pdf",
            ids_to_delete=["old-1"],
            new_ids=["new-1", "new-2"],
            embed_texts=["t1", "t2"],
            metas=[{"source": "policy.pdf"}, {"source": "policy.pdf"}],
            batch_add=lambda *args, **kwargs: None,
            cancel_check=_cancel_on_second_call,
        )

    assert deleted_batches == [["new-1", "new-2"]]


def test_incremental_dense_rolls_back_new_ids_on_cancel_after_upsert() -> None:
    from local_rag.ingest.cancel import IngestCancelled
    from local_rag.ingest.incremental_dense import commit_incremental_dense_writes

    deleted_batches: list[list[str]] = []

    class _FakeDenseStore:
        def upsert_batch(self, ids, docs, metas) -> None:
            pass

        def delete_by_ids(self, ids: list[str]) -> None:
            deleted_batches.append(list(ids))

    calls = {"count": 0}

    def _cancel_on_second_call() -> None:
        calls["count"] += 1
        if calls["count"] >= 2:
            raise IngestCancelled("user cancelled")

    with pytest.raises(IngestCancelled):
        commit_incremental_dense_writes(
            _FakeDenseStore(),
            source_name="policy.pdf",
            ids_to_delete=["old-1"],
            new_ids=["new-1"],
            embed_texts=["t1"],
            metas=[{"source": "policy.pdf"}],
            cancel_check=_cancel_on_second_call,
        )

    assert deleted_batches == [["new-1"]]


# ---------------------------------------------------------------------------
# Fix 3 [S4 High]: Atomic streaming upload preserves existing valid file
# ---------------------------------------------------------------------------


def test_streaming_upload_preserves_existing_file_on_validation_failure(tmp_path: Path) -> None:
    from api.services.streaming_upload import write_upload_stream

    dest = tmp_path / "contract.pdf"
    original_bytes = b"%PDF-1.7 valid existing contract"
    dest.write_bytes(original_bytes)

    class _FakeUpload:
        def __init__(self, data: bytes) -> None:
            self._buf = io.BytesIO(data)

        async def read(self, size: int = -1) -> bytes:
            return self._buf.read(size)

    # Invalid magic bytes for .pdf — must fail validation and keep original dest intact
    bad_upload = _FakeUpload(b"NOT_A_PDF_CONTENT")
    with pytest.raises(ValueError):
        asyncio.run(write_upload_stream(bad_upload, dest))

    assert dest.exists()
    assert dest.read_bytes() == original_bytes
    # No leftover temp files in directory
    assert [p.name for p in tmp_path.iterdir()] == ["contract.pdf"]

    # Size overflow — must also preserve original dest intact
    big_upload = _FakeUpload(b"%PDF-" + b"x" * 200)
    with pytest.raises(ValueError, match="exceeds maximum upload size"):
        asyncio.run(write_upload_stream(big_upload, dest, max_bytes=32))

    assert dest.read_bytes() == original_bytes
    assert [p.name for p in tmp_path.iterdir()] == ["contract.pdf"]


# ---------------------------------------------------------------------------
# Fix 4 [S4 High]: Atomic Lua Redis lock, default-ON, 120s TTL, cross-worker pause
# ---------------------------------------------------------------------------


def test_ingest_redis_lock_default_on_with_redis_url_and_atomic_lua(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.ingest import ingest_distributed_lock as lock_mod

    monkeypatch.setenv("REDIS_URL", "redis://fake:6379/0")
    monkeypatch.delenv("INGEST_REDIS_LOCK", raising=False)
    monkeypatch.delenv("INGEST_REDIS_LOCK_TTL_SECONDS", raising=False)
    assert lock_mod._distributed_lock_enabled() is True

    monkeypatch.setenv("INGEST_REDIS_LOCK", "0")
    assert lock_mod._distributed_lock_enabled() is False
    monkeypatch.delenv("INGEST_REDIS_LOCK", raising=False)

    eval_calls: list[tuple] = []
    set_calls: list[tuple] = []

    class _FakeRedis:
        def set(self, key, token, nx=False, ex=None):
            set_calls.append((key, token, nx, ex))
            return True

        def eval(self, script, numkeys, *args):
            eval_calls.append((script, numkeys, args))
            return 1

    monkeypatch.setattr(lock_mod, "_redis_client", lambda: _FakeRedis())
    with lock_mod.ingest_redis_lock(org_id="org-a", project_id="proj-1", label="ingest"):
        pass

    assert len(set_calls) == 1
    assert set_calls[0][3] == 120  # safe 120s default TTL instead of 7200s
    assert len(eval_calls) == 1
    assert "del" in eval_calls[0][0]


def test_pause_key_is_org_scoped_and_propagates_via_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.jobs import ingest_checkpoints

    assert ingest_checkpoints._pause_key("ns1", "org-a") != ingest_checkpoints._pause_key("ns1", "org-b")

    fake_store: dict[str, str] = {}

    class _FakeRedis:
        def set(self, key, val, ex=None):
            fake_store[key] = str(val)

        def delete(self, key):
            fake_store.pop(key, None)

        def exists(self, key):
            return 1 if key in fake_store else 0

    fake = _FakeRedis()
    monkeypatch.setenv("REDIS_URL", "redis://fake:6379/0")
    monkeypatch.setattr(ingest_checkpoints, "_redis_client", lambda: fake)
    monkeypatch.setattr("api.ingest_dispatch.ingest_job_is_running", lambda *a, **kw: True)

    assert ingest_checkpoints.request_ingest_pause("ns1", org_id="org-a") is True
    assert ingest_checkpoints.is_ingest_pause_requested("ns1", org_id="org-a") is True
    assert ingest_checkpoints.is_ingest_pause_requested("ns1", org_id="org-b") is False
    ingest_checkpoints.clear_ingest_pause("ns1", org_id="org-a")
    assert ingest_checkpoints.is_ingest_pause_requested("ns1", org_id="org-a") is False


# ---------------------------------------------------------------------------
# Fix 5 [S4 Medium]: Org chunk quota TOCTOU reservation
# ---------------------------------------------------------------------------


def test_reserve_org_chunk_quota_blocks_concurrent_overcommit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.ingest import org_quota

    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(org_quota, "ingest_org_chunk_quota", lambda org_id=None: 100)
    monkeypatch.setattr(org_quota, "org_indexed_chunk_count", lambda org_id: 80)

    # First reservation takes 15 chunks (80 + 15 = 95 <= 100)
    with org_quota.reserve_org_chunk_quota(org_id="org-quota-test", additional_chunks=15):
        # Second concurrent reservation of 10 chunks sees 80 + 15 + 10 = 105 > 100 -> blocked!
        with pytest.raises(RuntimeError, match="Organization chunk quota exceeded"):
            with org_quota.reserve_org_chunk_quota(org_id="org-quota-test", additional_chunks=10):
                pass

    # After release, 10 chunks succeeds cleanly (80 + 10 = 90 <= 100)
    with org_quota.reserve_org_chunk_quota(org_id="org-quota-test", additional_chunks=10):
        pass


# ---------------------------------------------------------------------------
# Fix 6 [S5 High]: BM25 sidecar reloads automatically when file/epoch changes
# ---------------------------------------------------------------------------


def test_bm25_sidecar_auto_reloads_when_corpus_or_epoch_changes(tmp_path: Path) -> None:
    from local_rag.index.bm25_sidecar import get_bm25_sidecar, reset_bm25_sidecar
    from local_rag.index.bm25_store import _write_json_corpus

    reset_bm25_sidecar()
    _write_json_corpus(
        tmp_path,
        ids=["c1", "c-pad1", "c-pad2"],
        documents=["alpha secret policy", "unrelated filler notes", "another generic handbook"],
        metadatas=[
            {"source": "a.md", "org_id": "org-a"},
            {"source": "pad1.md", "org_id": "org-a"},
            {"source": "pad2.md", "org_id": "org-a"},
        ],
        tokenized=[
            ["alpha", "secret", "policy"],
            ["unrelated", "filler", "notes"],
            ["another", "generic", "handbook"],
        ],
    )
    (tmp_path / ".kb_epoch").write_text("1", encoding="utf-8")

    sidecar = get_bm25_sidecar(db_path=tmp_path)
    hits1 = sidecar.search_bm25("alpha", n_results=5)
    assert len(hits1) == 1

    # Simulate peer worker deleting alpha and writing beta + bumping .kb_epoch
    _write_json_corpus(
        tmp_path,
        ids=["c2", "c-pad1", "c-pad2"],
        documents=["beta updated guide", "unrelated filler notes", "another generic handbook"],
        metadatas=[
            {"source": "b.md", "org_id": "org-a"},
            {"source": "pad1.md", "org_id": "org-a"},
            {"source": "pad2.md", "org_id": "org-a"},
        ],
        tokenized=[
            ["beta", "updated", "guide"],
            ["unrelated", "filler", "notes"],
            ["another", "generic", "handbook"],
        ],
    )
    (tmp_path / ".kb_epoch").write_text("2", encoding="utf-8")

    # Peer worker calling get_bm25_sidecar (or searching existing binding) must see beta, not alpha
    sidecar2 = get_bm25_sidecar(db_path=tmp_path)
    assert sidecar2.search_bm25("alpha", n_results=5) == []
    hits2 = sidecar2.search_bm25("beta", n_results=5)
    assert len(hits2) == 1
    assert hits2[0].chunk_id == "c2"
    reset_bm25_sidecar()


# ---------------------------------------------------------------------------
# Fix 7 [S5 High]: HybridQueryCache no global epoch thrashing across projects
# ---------------------------------------------------------------------------


def test_hybrid_query_cache_does_not_thrash_across_projects_with_different_epochs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.index.types import SearchResult
    from local_rag.vectorstore import query_cache as qc

    cache = qc.HybridQueryCache(maxsize=16)
    state = {"identity": "org-a|proj-a", "epoch": "100"}
    monkeypatch.setattr(qc, "_active_store_identity", lambda: state["identity"])
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setattr(qc, "read_kb_revision_marker", lambda: state["epoch"])
    monkeypatch.setattr(qc, "read_effective_kb_epoch", lambda: state["epoch"])

    hit_a = [SearchResult(document="doc A", source="a.md", doc_type="MD", page=1, vector_score=0.9)]
    hit_b = [SearchResult(document="doc B", source="b.md", doc_type="MD", page=1, vector_score=0.8)]

    key_a = cache.make_key(embedding_model="m1", query="q", top_k=5, where=None)
    cache.set(key_a, hit_a)

    # Switch to Project B with a different epoch — must NOT evict Project A's cache entry!
    state["identity"] = "org-a|proj-b"
    state["epoch"] = "250"
    key_b = cache.make_key(embedding_model="m1", query="q", top_k=5, where=None)
    cache.set(key_b, hit_b)

    # Switch back to Project A — must still be a cache HIT!
    state["identity"] = "org-a|proj-a"
    state["epoch"] = "100"
    restored_a = cache.get(key_a)
    assert restored_a is not None
    assert restored_a[0].document == "doc A"

    # When Project A's epoch bumps, new key misses cleanly
    state["epoch"] = "101"
    key_a_new = cache.make_key(embedding_model="m1", query="q", top_k=5, where=None)
    assert cache.get(key_a_new) is None


# ---------------------------------------------------------------------------
# Fix 8 [S5 High]: dimension_guard checks embedding_model & passes org_id
# ---------------------------------------------------------------------------


def test_pgvector_dimension_guard_passes_org_id_and_rejects_same_dim_model_swap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.index.dense.pgvector_store import PgVectorDenseStore
    from local_rag.ingest import dimension_guard as dg
    from local_rag.ingest.errors import DimensionMismatch

    seen_org_ids: list[str | None] = []

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql: str, params=()):
            res = MagicMock()
            if "kb_vector_indexes" in sql:
                res.fetchone.return_value = ("text-embedding-ada-002",)
            elif "vector_dims" in sql:
                res.fetchone.return_value = (1536,)
            else:
                res.fetchone.return_value = None
            return res

    store = PgVectorDenseStore(
        table="kb_chunks",
        collection="proj_kb",
        embedding_model="text-embedding-3-small",
    )
    monkeypatch.setattr(store, "count", lambda org_id=None: 5)

    def _fake_conn(*, org_id=None):
        seen_org_ids.append(org_id)
        return _FakeConn()

    monkeypatch.setattr(store, "_connection", _fake_conn)
    cfg = SimpleNamespace(models=SimpleNamespace(embedding_model="text-embedding-3-small"))
    monkeypatch.setattr(dg, "active_rag_config", lambda: cfg)
    monkeypatch.setattr("local_rag.org.context.get_active_org_id", lambda: "org-tenant-1")

    # Even though both models are 1536-dim, model swap must raise DimensionMismatch!
    with pytest.raises(DimensionMismatch, match="text-embedding-ada-002"):
        dg.assert_dense_store_dimension_compatible(store)

    assert "org-tenant-1" in seen_org_ids


# ---------------------------------------------------------------------------
# Fix 9 [S5 High]: Workspace permission revocation ACL sync + ACL overfetch
# ---------------------------------------------------------------------------


def test_build_retagged_metadatas_updates_acl_fields() -> None:
    from local_rag.org.metadata_retag import build_retagged_metadatas
    from local_rag.security.document_acl import ACCESS_MODE_KEY, ACCESS_READ_KEY, acl_fields_from_node
    from local_rag.workspace.schema import StructureNode

    node = StructureNode(
        id="n1",
        type="collection",
        display_name="HR",
        project_id="hr-kb",
        permissions={"read": ["user-alice"]},
    )
    acl = acl_fields_from_node(node)
    updated = build_retagged_metadatas(
        metas=[{"source": "sal.pdf", ACCESS_MODE_KEY: "restricted", ACCESS_READ_KEY: "user-alice,user-bob"}],
        project_id="hr-kb",
        org_id="org-1",
        node_id="n1",
        tags={},
        acl_fields=acl,
    )
    assert updated[0][ACCESS_MODE_KEY] == "restricted"
    assert updated[0][ACCESS_READ_KEY] == "user-alice"


def test_acl_overfetch_prevents_top_k_starvation(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.index.types import SearchResult
    from local_rag.retrieval.retrieval_execute_phases import (
        RankedPhase,
        _acl_overfetch_top_k,
        apply_acl_filter,
    )
    from local_rag.security.request_principal import RequestPrincipal

    regular_user = RequestPrincipal(
        user_id="u-emp",
        email="emp@example.com",
        is_platform_admin=False,
    )
    admin_user = RequestPrincipal(
        user_id="u-admin",
        email="admin@example.com",
        is_platform_admin=True,
    )

    monkeypatch.setattr("local_rag.security.request_principal.get_request_principal", lambda: regular_user)
    assert _acl_overfetch_top_k(5) >= 20

    monkeypatch.setattr("local_rag.security.request_principal.get_request_principal", lambda: admin_user)
    assert _acl_overfetch_top_k(5) == 5

    # Simulate overfetched ranked list: top 5 are restricted, next 3 are open -> user gets 3 open hits (capped at max_results=2 -> 2)
    monkeypatch.setattr("local_rag.security.document_acl.get_request_principal", lambda: regular_user)
    ranked = [
        SearchResult(document=f"secret-{i}", source="s.pdf", doc_type="PDF", page=i, vector_score=0.95, rerank_score=0.95, access_mode="restricted", access_read="u-exec")
        for i in range(5)
    ] + [
        SearchResult(document=f"open-{i}", source="o.pdf", doc_type="PDF", page=i, vector_score=0.85, rerank_score=0.85, access_mode="open")
        for i in range(3)
    ]
    phase = RankedPhase(ranked=ranked, reranker_used=True, rerank_ms=1.0, top_score=0.95, status="ok", message="ok", diagnostics=None)
    filtered_phase, dropped = apply_acl_filter(phase, max_results=2)
    assert dropped == 5
    assert len(filtered_phase.ranked) == 2
    assert [h.document for h in filtered_phase.ranked] == ["open-0", "open-1"]


# ---------------------------------------------------------------------------
# Fix 10 [S5 Medium]: Multi-operator filters ANDed + AST depth & $in size caps
# ---------------------------------------------------------------------------


def test_pgvector_multi_operator_predicate_combines_all_operators_with_and() -> None:
    from local_rag.index.filters_pgvector import translate_index_filter_to_sql

    sql, params = translate_index_filter_to_sql(
        {"source": {"$eq": "a.pdf", "$in": ["a.pdf", "b.pdf"]}},
        table_alias="c",
    )
    assert "c.source = %s" in sql
    assert "c.source IN (%s, %s)" in sql
    assert " AND " in sql
    assert params == ["a.pdf", "a.pdf", "b.pdf"]


def test_pgvector_filter_enforces_in_list_size_and_depth_caps() -> None:
    from local_rag.index.filters_pgvector import translate_index_filter_to_sql
    from local_rag.index.vector_validation import MAX_FILTER_DEPTH, MAX_FILTER_IN_VALUES

    with pytest.raises(ValueError, match="exceeds maximum list size"):
        translate_index_filter_to_sql(
            {"source": {"$in": [f"doc-{i}.pdf" for i in range(MAX_FILTER_IN_VALUES + 1)]}},
        )

    nested: dict = {"source": {"$eq": "a.pdf"}}
    for _ in range(MAX_FILTER_DEPTH + 2):
        nested = {"$and": [nested]}
    with pytest.raises(ValueError, match="nesting depth"):
        translate_index_filter_to_sql(nested)


def test_qdrant_multi_operator_and_in_size_cap() -> None:
    from local_rag.index.filters_qdrant_clause import build_field_conditions
    from local_rag.index.vector_validation import MAX_FILTER_IN_VALUES

    class _FakeModels:
        class MatchValue:
            def __init__(self, *, value):
                self.value = value

        class MatchAny:
            def __init__(self, *, any):
                self.any = any

        class FieldCondition:
            def __init__(self, *, key, match):
                self.key = key
                self.match = match

    conds = build_field_conditions(
        {"source": {"$eq": "a.pdf", "$in": ["a.pdf", "b.pdf"]}},
        _FakeModels,
    )
    assert len(conds) == 2

    with pytest.raises(ValueError, match="exceeds maximum list size"):
        build_field_conditions(
            {"source": {"$in": [f"d-{i}" for i in range(MAX_FILTER_IN_VALUES + 1)]}},
            _FakeModels,
        )
