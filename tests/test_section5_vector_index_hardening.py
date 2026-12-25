"""Section 5 hardening tests: vector indexes, schema translation, RLS, and BM25 safety."""

from __future__ import annotations

import json
import math
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from local_rag.index.bm25_object_storage import (
    BM25_JSON_NAME,
    LocalFilesystemBM25Backend,
    S3BM25StorageBackend,
)
from local_rag.index.bm25_sidecar import get_bm25_sidecar, reset_bm25_sidecar
from local_rag.index.bm25_store import (
    _metadata_matches_where,
    _sign_bytes,
    load_bm25_payload,
    search_bm25_payload,
)
from local_rag.index.bm25_store_backend import FilesystemBm25Store
from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.dense.chroma_store import ChromaDenseStore
from local_rag.index.dense.pgvector_hnsw import ensure_hnsw_index
from local_rag.index.dense.pgvector_store import PgVectorDenseStore
from local_rag.index.dense.qdrant_store import QdrantDenseStore
from local_rag.index.engines._helpers import merge_org_filter, vector_literal
from local_rag.index.engines.chroma_engine import ChromaEngine
from local_rag.index.engines.pgvector_engine import PgVectorEngine
from local_rag.index.engines.qdrant_engine import QdrantEngine
from local_rag.index.filters import org_id_from_index_filter
from local_rag.index.filters_chroma import translate_index_filter_to_chroma
from local_rag.index.filters_pgvector import translate_index_filter_to_sql
from local_rag.index.vector_validation import MAX_FILTER_DEPTH, validate_vector, validate_vector_batch
from local_rag.org.isolation import OrgIsolationError


# ── 1. SQL & Filter Injection Safety ──────────────────────────────────────────


def test_pgvector_filter_rejects_sql_injection_table_alias() -> None:
    with pytest.raises(ValueError, match="Invalid table_alias"):
        translate_index_filter_to_sql(
            {"source": {"$eq": "a.pdf"}},
            table_alias="c; DROP TABLE kb_chunks; --",
        )


def test_pgvector_hnsw_rejects_sql_injection_table_name() -> None:
    conn = MagicMock()
    with pytest.raises(ValueError, match="Invalid pgvector table name"):
        ensure_hnsw_index(
            conn,
            table="kb_chunks; DROP TABLE users",
            collection="kb",
            org_id="org-a",
            embedding_dim=4,
        )


def test_sibling_predicates_preserved_alongside_logical_ops() -> None:
    ast = {
        "$or": [{"source": {"$eq": "a.pdf"}}, {"source": {"$eq": "b.pdf"}}],
        "org_id": {"$eq": "org-a"},
    }
    sql, params = translate_index_filter_to_sql(ast)
    assert "c.org_id = %s" in sql
    assert "org-a" in params
    assert "a.pdf" in params and "b.pdf" in params

    assert _metadata_matches_where({"source": "a.pdf", "org_id": "org-a"}, ast) is True
    assert _metadata_matches_where({"source": "a.pdf", "org_id": "org-b"}, ast) is False

    pytest.importorskip("qdrant_client")
    from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant

    qf = translate_index_filter_to_qdrant(ast)
    assert qf is not None and len(qf.must) == 2


def test_empty_or_and_malformed_logical_clauses_fail_closed() -> None:
    sql, _ = translate_index_filter_to_sql({"$or": []})
    assert sql == "FALSE"
    sql_bad, _ = translate_index_filter_to_sql({"$and": ["not-a-dict"]})
    assert sql_bad == "FALSE"
    sql_empty_pred, _ = translate_index_filter_to_sql({"source": {}})
    assert sql_empty_pred == "FALSE"

    assert _metadata_matches_where({"source": "a.pdf"}, {"$or": []}) is False
    assert _metadata_matches_where({"source": "a.pdf"}, {"$and": ["bad"]}) is False
    assert _metadata_matches_where({"source": "a.pdf"}, {"source": {}}) is False

    pytest.importorskip("qdrant_client")
    from local_rag.index.filters_qdrant import translate_index_filter_to_qdrant

    qf = translate_index_filter_to_qdrant({"$or": []})
    assert qf is not None and qf.must
    assert getattr(qf.must[0], "has_id", None) == []
    with pytest.raises(ValueError, match="non-dict"):
        translate_index_filter_to_qdrant({"$and": ["bad"]})


def test_filter_depth_and_null_byte_key_guards() -> None:
    deep: dict = {"source": {"$eq": "a.pdf"}}
    for _ in range(MAX_FILTER_DEPTH + 3):
        deep = {"$and": [deep]}

    with pytest.raises(ValueError, match="nesting depth"):
        translate_index_filter_to_sql(deep)
    with pytest.raises(ValueError, match="nesting depth"):
        translate_index_filter_to_chroma(deep)
    assert _metadata_matches_where({"source": "a.pdf"}, deep) is False

    with pytest.raises(ValueError, match="Invalid filter key"):
        translate_index_filter_to_sql({"bad\x00key": {"$eq": "x"}})
    with pytest.raises(ValueError, match="Unsupported filter operator"):
        translate_index_filter_to_chroma({"source": {"$regex": ".*"}})


def test_bm25_type_filter_is_case_insensitive_like_pgvector() -> None:
    ast = {"type": {"$eq": "pdf"}}
    assert _metadata_matches_where({"type": "PDF"}, ast) is True
    assert _metadata_matches_where({"type": "docx"}, ast) is False


# ── 2. Tenant Isolation & RLS Enforcement ─────────────────────────────────────


def test_merge_org_filter_blocks_foreign_org_and_preserves_siblings() -> None:
    merged = merge_org_filter("org-a", {"$and": [{"source": {"$eq": "a.pdf"}}], "type": {"$eq": "pdf"}})
    assert "$and" in merged
    assert {"org_id": {"$eq": "org-a"}} in merged["$and"]

    with pytest.raises(OrgIsolationError):
        merge_org_filter("org-a", {"org_id": {"$eq": "org-b"}})
    with pytest.raises(OrgIsolationError):
        merge_org_filter("org-a", {"$or": [{"org_id": {"$eq": "org-b"}}]})
    with pytest.raises(OrgIsolationError):
        org_id_from_index_filter({"$and": [{"org_id": {"$eq": "org-a"}}, {"org_id": {"$eq": "org-b"}}]})


def test_pgvector_engine_propagates_org_id_for_rls_and_blocks_cross_org_upsert(monkeypatch) -> None:
    seen_orgs: list[str | None] = []

    class _FakeConn:
        def execute(self, sql, params=None):
            res = MagicMock()
            res.fetchall.return_value = []
            res.fetchone.return_value = (0,)
            return res

        @contextmanager
        def transaction(self):
            yield

    @contextmanager
    def _fake_conn(*, org_id=None):
        seen_orgs.append(org_id)
        yield _FakeConn()

    monkeypatch.setattr("local_rag.db.pgvector_pool.get_pgvector_connection", _fake_conn)
    monkeypatch.setattr("local_rag.index.dense.pgvector_hnsw.ensure_hnsw_index_for_slice", lambda **_kw: None)

    engine = PgVectorEngine(table="kb_chunks")
    with pytest.raises(OrgIsolationError, match="cross-org upsert"):
        engine.upsert(
            "kb",
            [[0.1, 0.2], [0.3, 0.4]],
            ["d1", "d2"],
            [{"chunk_id": "c1", "org_id": "org-a"}, {"chunk_id": "c2", "org_id": "org-b"}],
        )

    engine.upsert("kb", [[0.1, 0.2]], ["d1"], [{"chunk_id": "c1", "org_id": "org-a"}])
    engine.query("kb", [0.1, 0.2], 5, "org-a", {})
    engine.count("kb", "org-a")
    list(engine.iter_batches("kb", "org-a", batch_size=0))
    assert seen_orgs == ["org-a", "org-a", "org-a", "org-a"]


def test_pgvector_store_blocks_cross_org_upsert_and_metadata_update() -> None:
    store = PgVectorDenseStore(table="kb_chunks", collection="kb", embedding_model="m")

    with pytest.raises(OrgIsolationError, match="cross-org upsert"):
        store.upsert_batch(
            ["c1", "c2"],
            ["d1", "d2"],
            [{"org_id": "org-a", "source": "a.pdf"}, {"org_id": "org-b", "source": "b.pdf"}],
        )

    with pytest.raises(OrgIsolationError, match="cross-org metadata update"):
        store.update_metadatas_batch(
            ["c1"],
            [{"org_id": "org-b", "source": "a.pdf"}],
            org_id="org-a",
        )

    with pytest.raises(OrgIsolationError):
        store.query_by_text("q", 5, {"org_id": {"$eq": "org-b"}}, org_id="org-a")


def test_qdrant_store_update_metadatas_scopes_set_payload_by_org_id() -> None:
    pytest.importorskip("qdrant_client")
    from qdrant_client.http import models

    store = QdrantDenseStore(url="http://localhost:6333", collection="kb", embedding_model="m")
    fake_client = MagicMock()
    store._client = fake_client

    updated = store.update_metadatas_batch(
        ["chunk_1"],
        [{"org_id": "org-a", "source": "doc.pdf"}],
        org_id="org-a",
    )
    assert updated == 1
    call_kwargs = fake_client.set_payload.call_args.kwargs
    selector = call_kwargs["points"]
    assert isinstance(selector, models.Filter)
    keys = [getattr(cond, "key", None) for cond in selector.must]
    assert "org_id" in keys
    assert any(isinstance(cond, models.HasIdCondition) for cond in selector.must)


def test_chroma_store_blocks_cross_org_upsert_and_handles_zero_top_k() -> None:
    coll = MagicMock()
    store = ChromaDenseStore(coll, embed_query=lambda _t: [[0.1, 0.2]])

    with pytest.raises(OrgIsolationError, match="cross-org upsert"):
        store.upsert_batch(
            ["c1", "c2"],
            ["d1", "d2"],
            [{"org_id": "org-a"}, {"org_id": "org-b"}],
        )
    assert store.query_by_text("hello", 0, org_id="org-a") == []


def test_bm25_sidecar_isolates_bindings_per_tenant_path(tmp_path: Path, monkeypatch) -> None:
    reset_bm25_sidecar()
    dir_a = tmp_path / "orgs" / "org-a" / "bm25" / "p1"
    dir_b = tmp_path / "orgs" / "org-b" / "bm25" / "p1"
    dir_a.mkdir(parents=True)
    dir_b.mkdir(parents=True)

    active_path = {"path": dir_a}
    monkeypatch.setattr("local_rag.config.active_bm25_path", lambda: active_path["path"])

    binding_a = get_bm25_sidecar()
    active_path["path"] = dir_b
    binding_b = get_bm25_sidecar()
    assert binding_a is not binding_b
    reset_bm25_sidecar()


def test_hybrid_query_cache_key_separates_orgs(monkeypatch) -> None:
    from local_rag.vectorstore.query_cache import HybridQueryCache

    current_org = {"id": "org-a"}
    monkeypatch.setattr("local_rag.org.context.get_active_org_id", lambda: current_org["id"])
    monkeypatch.setattr("local_rag.vectorstore.query_cache.read_kb_revision_marker", lambda: "rev1")

    key_a = HybridQueryCache.make_key(embedding_model="m", query="hello", top_k=5, where=None)
    current_org["id"] = "org-b"
    key_b = HybridQueryCache.make_key(embedding_model="m", query="hello", top_k=5, where=None)
    assert key_a != key_b


def test_qdrant_backend_status_handles_missing_org_id_gracefully(monkeypatch) -> None:
    from local_rag.index.backends_extra import QdrantBm25Backend

    fake_store = MagicMock()
    fake_store.is_ready.return_value = True
    fake_store._url = "http://localhost:6333"
    fake_store._collection = "kb"
    monkeypatch.setattr(
        "local_rag.index.dense.qdrant_store.QdrantDenseStore.from_runtime_config",
        lambda **_kw: fake_store,
    )
    monkeypatch.setattr("local_rag.org.context.get_active_org_id", lambda: "")

    st = QdrantBm25Backend().status()
    assert st.ready is True
    assert st.chunk_count == 0
    fake_store.count.assert_not_called()


# ── 3. Schema & Vector Validation ─────────────────────────────────────────────


def test_coerce_metadata_drops_non_finite_floats() -> None:
    row = coerce_metadata_row({
        "source": "doc.pdf",
        "score": float("nan"),
        "ratio": float("inf"),
        "valid": 1.5,
        "bad_list": [1.0, float("nan")],
        "good_list": ["a", "b"],
    })
    assert "score" not in row
    assert "ratio" not in row
    assert row["valid"] == 1.5
    assert row["good_list"] == ["a", "b"]
    # Strict JSON (allow_nan=False) must succeed
    json.dumps(row, allow_nan=False)


def test_vector_validation_rejects_empty_nan_inf_and_dim_mismatch() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        validate_vector([])
    with pytest.raises(ValueError, match="non-finite"):
        validate_vector([0.1, math.nan])
    with pytest.raises(ValueError, match="non-finite"):
        validate_vector([math.inf, 0.2])
    with pytest.raises(ValueError, match="non-numeric boolean"):
        validate_vector([True, 0.2])
    with pytest.raises(ValueError, match="dimension mismatch"):
        validate_vector_batch([[0.1, 0.2], [0.1, 0.2, 0.3]])
    with pytest.raises(ValueError, match="non-finite"):
        vector_literal([0.1, float("-inf")])


def test_engines_reject_invalid_vectors_and_empty_collection() -> None:
    pg = PgVectorEngine(table="kb_chunks")
    with pytest.raises(ValueError, match="non-finite"):
        pg.upsert("kb", [[0.1, float("nan")]], ["d1"], [{"chunk_id": "c1", "org_id": "org-a"}])

    qd = QdrantEngine(url="http://localhost:6333")
    with pytest.raises(ValueError, match="collection_name is required"):
        qd.upsert("", [[0.1, 0.2]], ["d1"], [{"chunk_id": "c1", "org_id": "org-a"}])
    with pytest.raises(ValueError, match="dimension mismatch"):
        qd.upsert(
            "kb",
            [[0.1, 0.2], [0.1]],
            ["d1", "d2"],
            [{"chunk_id": "c1", "org_id": "org-a"}, {"chunk_id": "c2", "org_id": "org-a"}],
        )

    ch = ChromaEngine(org_id="org-a")
    with pytest.raises(ValueError, match="dimension must be positive"):
        ch.create_collection("kb", 0)
    with pytest.raises(ValueError, match="non-finite"):
        ch.query("kb", [float("inf")], 5, "org-a", {})


# ── 4. BM25 Path Containment, Atomic Writes, S3 Inline-HMAC & Wipe ───────────


def test_bm25_storage_backends_block_path_traversal(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.index.bm25_object_storage.project_bm25_path",
        lambda org, proj: tmp_path / org / "bm25" / proj,
    )
    local = LocalFilesystemBM25Backend()
    for bad in ("../escape.json", "a/b.json", "a\\b.json", "x\x00y", ".."):
        with pytest.raises(ValueError, match="Invalid object_name"):
            local.write("org-a", "proj-1", bad, b"{}")
    with pytest.raises(ValueError, match="Invalid org_id"):
        local.read("../other", "proj-1", BM25_JSON_NAME)

    s3 = S3BM25StorageBackend(bucket="my-bucket", prefix="bm25/")
    with pytest.raises(ValueError, match="Invalid project_id"):
        s3._object_key("org-a", "../other", BM25_JSON_NAME)
    with pytest.raises(ValueError, match="Invalid object_name"):
        s3._object_key("org-a", "proj-1", "../../secret")


def test_bm25_local_write_and_epoch_are_atomic(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "local_rag.index.bm25_object_storage.project_bm25_path",
        lambda org, proj: tmp_path / org / "bm25" / proj,
    )
    local = LocalFilesystemBM25Backend()
    local.write("org-a", "proj-1", BM25_JSON_NAME, b'{"ok":true}')
    assert local.read("org-a", "proj-1", BM25_JSON_NAME) == b'{"ok":true}'
    target_dir = tmp_path / "org-a" / "bm25" / "proj-1"
    assert not list(target_dir.glob("*.tmp"))

    fs_store = FilesystemBm25Store()
    fs_store.publish_epoch(target_dir, "123456")
    assert fs_store.read_epoch(target_dir) == "123456"
    assert not list(target_dir.glob("*.tmp"))


def test_bm25_loads_inline_hmac_json_from_remote_s3_without_local_cache(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("SMARTD_BM25_HMAC_KEY", "test-section5-hmac-key")
    db_path = tmp_path / "orgs" / "org-remote" / "bm25" / "proj-1"
    db_path.mkdir(parents=True)

    payload = {
        "version": 2,
        "ids": ["c1"],
        "documents": ["enterprise rag vector index"],
        "metadatas": [{"org_id": "org-remote", "source": "spec.pdf"}],
        "tokenized": [["enterprise", "rag", "vector", "index"]],
    }
    inner_text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    payload["hmac"] = _sign_bytes(inner_text.encode("utf-8"))
    signed_bytes = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")

    seen_org_ids: list[str | None] = []

    class _FakeRemoteStorage:
        def read(self, org_id: str, project_id: str, object_name: str) -> bytes | None:
            if org_id == "org-remote" and project_id == "proj-1" and object_name == BM25_JSON_NAME:
                return signed_bytes
            return None

    def _fake_backend_name(org_id=None):
        seen_org_ids.append(org_id)
        return "s3"

    monkeypatch.setattr("local_rag.index.bm25_object_storage.bm25_storage_backend_name", _fake_backend_name)
    monkeypatch.setattr(
        "local_rag.index.bm25_object_storage.resolve_bm25_object_storage",
        lambda org_id=None: _FakeRemoteStorage(),
    )

    loaded = load_bm25_payload(db_path)
    assert loaded is not None
    assert loaded["ids"] == ["c1"]
    assert "org-remote" in seen_org_ids
    assert search_bm25_payload(loaded, "vector", 0) == []


def test_wipe_vector_index_passes_collection_name_and_wipes_bm25_path(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from local_rag.index.wipe import wipe_vector_index

    bm25_dir = tmp_path / "bm25_dir"
    vec_dir = tmp_path / "vec_dir"
    bm25_dir.mkdir()
    vec_dir.mkdir()
    (bm25_dir / BM25_JSON_NAME).write_text("{}", encoding="utf-8")

    fake_store = SimpleNamespace(_collection="default_kb", wipe_collection=MagicMock(return_value=3))
    monkeypatch.setattr("local_rag.index.wipe._resolve_active_backend", lambda: "pgvector")
    monkeypatch.setattr("local_rag.index.dense.factory.resolve_runtime_dense_store", lambda: fake_store)
    monkeypatch.setattr("local_rag.config.active_bm25_path", lambda: bm25_dir)
    monkeypatch.setattr("local_rag.config.active_vector_db_path", lambda: vec_dir)

    wipe_vector_index(collection_name="custom_coll", org_id="org-a")
    assert fake_store._collection == "custom_coll"
    fake_store.wipe_collection.assert_called_once_with(org_id="org-a")
    assert not (bm25_dir / BM25_JSON_NAME).exists()
