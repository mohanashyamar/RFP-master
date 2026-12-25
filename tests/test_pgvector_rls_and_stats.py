"""Tests for pgvector RLS org_id propagation and backend-aware org/workspace operations."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


class _FakeConn:
    def __init__(self, rows=None, one=None, rowcount: int = 1) -> None:
        self.executed: list[tuple[str, object]] = []
        self.committed = False
        self._rows = list(rows or [])
        self._one = one
        self._rowcount = rowcount

    def execute(self, sql: str, params=None):
        self.executed.append((sql, params))
        return SimpleNamespace(
            fetchall=lambda: list(self._rows),
            fetchone=lambda: self._one,
            rowcount=self._rowcount,
        )

    def commit(self) -> None:
        self.committed = True


class _FakeAsyncConn:
    def __init__(self) -> None:
        self.executed: list[tuple[str, object]] = []

    async def execute(self, sql: str, params=None) -> None:
        self.executed.append((sql, params))


def test_configure_connection_rls_uses_explicit_org_id_when_context_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.db.rls import RLS_ORG_SETTING, configure_connection_rls
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.delenv("POSTGRES_RLS_ENABLED", raising=False)
    conn = _FakeConn()
    token = set_active_org_id(None)
    try:
        configure_connection_rls(conn, bypass_rls=False, org_id="rag-studio-demo")
    finally:
        reset_active_org_id(token)

    assert conn.executed == [
        ("SET LOCAL ROLE smartd_app", None),
        ("SELECT set_config(%s, %s, true)", (RLS_ORG_SETTING, "rag-studio-demo")),
    ]


def test_configure_connection_rls_async_uses_explicit_org_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.db.rls import RLS_ORG_SETTING, configure_connection_rls_async
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.delenv("POSTGRES_RLS_ENABLED", raising=False)
    conn = _FakeAsyncConn()
    token = set_active_org_id(None)
    try:
        asyncio.run(
            configure_connection_rls_async(conn, bypass_rls=False, org_id="rag-studio-demo")
        )
    finally:
        reset_active_org_id(token)

    assert conn.executed == [
        ("SET LOCAL ROLE smartd_app", None),
        ("SELECT set_config(%s, %s, true)", (RLS_ORG_SETTING, "rag-studio-demo")),
    ]


def test_get_pgvector_connection_passes_org_id_to_rls(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db import pgvector_pool
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    fake_conn = _FakeConn()
    rls_calls: list[tuple[bool, str | None]] = []

    class _FakePool:
        @contextmanager
        def connection(self):
            yield fake_conn

    monkeypatch.setattr(pgvector_pool, "_get_pool", lambda *, org_id=None: _FakePool())
    monkeypatch.setattr(
        "local_rag.db.rls.configure_connection_rls",
        lambda _conn, *, bypass_rls, org_id=None: rls_calls.append((bypass_rls, org_id)),
    )
    monkeypatch.setattr("local_rag.db.rls.reset_connection_rls", lambda _conn: None)

    token = set_active_org_id(None)
    try:
        with pgvector_pool.get_pgvector_connection(org_id="rag-studio-demo") as conn:
            assert conn is fake_conn
    finally:
        reset_active_org_id(token)

    assert rls_calls == [(False, "rag-studio-demo")]


def test_pgvector_store_methods_forward_org_id_to_connection() -> None:
    from local_rag.index.dense.pgvector_store import PgVectorDenseStore

    store = PgVectorDenseStore(table="kb_chunks", collection="kb_demo", embedding_model="m")
    seen_orgs: list[str | None] = []
    fake_conn = _FakeConn(
        rows=[("c1", "Handbook text", {"source": "lumen-handbook.md", "doc_hash": "h1"})],
        one=(3,),
    )

    @contextmanager
    def _fake_connection(*, org_id: str | None = None):
        seen_orgs.append(org_id)
        yield fake_conn

    with patch.object(store, "_connection", side_effect=_fake_connection, autospec=True):
        batches = list(store.iter_all_chunks(org_id="rag-studio-demo"))
        count = store.count(org_id="rag-studio-demo")
        deleted = store.delete_by_source("lumen-handbook.md", org_id="rag-studio-demo")
        wiped = store.wipe_collection(org_id="rag-studio-demo")
        updated = store.update_metadatas_batch(
            ["c1"],
            [{"org_id": "rag-studio-demo", "project_id": "rag-studio-demo", "source": "lumen-handbook.md"}],
            org_id="rag-studio-demo",
        )

    assert len(batches) == 1
    assert count == 3
    assert deleted == 3
    assert wiped == 3
    assert updated == 1
    assert seen_orgs == [
        "rag-studio-demo",
        "rag-studio-demo",
        "rag-studio-demo",
        "rag-studio-demo",
        "rag-studio-demo",
    ]


def test_list_ingest_files_reports_pgvector_demo_files_indexed_without_active_org(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.ingest_runtime import list_ingest_files
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    for name in ("lumen-handbook.md", "lumen-product-guide.md", "lumen-security-faq.md"):
        (tmp_path / name).write_text(f"# {name}\nSample content.\n", encoding="utf-8")

    manifest = SimpleNamespace(index={"backend": "pgvector", "collection": "kb_rag_studio_demo"})
    monkeypatch.setattr("local_rag.project.loader.load_manifest", lambda _pid: manifest)
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _pid, idx: dict(idx or {}),
    )

    class _FakePgStore:
        _collection = ""

        def iter_all_chunks(self, *, org_id: str | None = None, batch_size: int = 5000):
            assert org_id == "rag-studio-demo"
            yield (
                ["c1", "c2", "c3"],
                ["d1", "d2", "d3"],
                [
                    {"source": "lumen-handbook.md", "doc_hash": "h1"},
                    {"source": "lumen-product-guide.md", "doc_hash": "h2"},
                    {"source": "lumen-security-faq.md", "doc_hash": "h3"},
                ],
            )

    monkeypatch.setattr(
        "local_rag.index.dense.pgvector_store.PgVectorDenseStore.from_runtime_config",
        classmethod(lambda cls, *, catalog_row=None, org_id=None: _FakePgStore()),
    )

    monkeypatch.setattr("local_rag.org.storage.require_project_org_id", lambda _pid: "rag-studio-demo")
    token = set_active_org_id(None)
    try:
        payload = list_ingest_files(
            tmp_path,
            project_id="rag-studio-demo",
        )
    finally:
        reset_active_org_id(token)

    by_name = {row["name"]: row for row in payload["files"]}
    assert set(by_name) == {"lumen-handbook.md", "lumen-product-guide.md", "lumen-security-faq.md"}
    for row in by_name.values():
        assert row["status"] == "indexed"
        assert row["chunk_count"] == 1


def test_org_chunk_stats_counts_pgvector_without_touching_chroma(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.ingest.org_quota import assert_org_chunk_quota_headroom, org_indexed_chunk_count
    from local_rag.org.chunk_stats import org_chunk_stats

    monkeypatch.setattr("local_rag.org.chunk_stats.project_ids_for_org", lambda _oid: ["rag-studio-demo"])
    monkeypatch.setattr(
        "local_rag.org.chunk_stats.load_manifest",
        lambda _pid: SimpleNamespace(index={"backend": "pgvector", "collection": "kb_rag_studio_demo"}),
    )
    monkeypatch.setattr(
        "local_rag.org.chunk_stats.resolve_vector_index_for_project",
        lambda _pid, idx: dict(idx or {}),
    )
    monkeypatch.setattr(
        "local_rag.vectorstore.chroma_client.create_chroma_client",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("Chroma should not be called for pgvector orgs")),
    )
    fake_store = MagicMock()
    fake_store.count.return_value = 3
    monkeypatch.setattr(
        "local_rag.org.chunk_stats.open_dense_store_for_project",
        lambda backend, *, collection, org_id: fake_store,
    )

    stats = org_chunk_stats("rag-studio-demo")
    assert stats == {"chunk_count": 3, "collection_count": 1}
    fake_store.count.assert_called_once_with(org_id="rag-studio-demo")

    assert org_indexed_chunk_count("rag-studio-demo") == 3
    monkeypatch.setenv("INGEST_ORG_CHUNK_QUOTA", "4")
    with pytest.raises(RuntimeError, match="quota exceeded"):
        assert_org_chunk_quota_headroom(org_id="rag-studio-demo", additional_chunks=2)


def test_workspace_explorer_lists_and_deletes_pgvector_documents(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.workspace.explorer import (
        ExplorerFilters,
        ExplorerListRequest,
        delete_scope_document,
        list_scope_documents,
        list_scope_facets,
    )

    fake_store = MagicMock()
    fake_store.iter_all_chunks.return_value = [
        (
            ["c1", "c2"],
            ["Handbook", "Security FAQ"],
            [
                {"project_id": "rag-studio-demo", "source": "lumen-handbook.md", "type": "md", "team": "ops"},
                {"project_id": "rag-studio-demo", "source": "lumen-security-faq.md", "type": "md", "team": "sec"},
            ],
        )
    ]
    fake_store.delete_by_source.return_value = 1

    monkeypatch.setattr("local_rag.workspace.explorer.collection_project_ids_for_scope", lambda _s: ["rag-studio-demo"])
    monkeypatch.setattr("local_rag.workspace.explorer._org_id_from_scope", lambda _s, _p: "rag-studio-demo")
    monkeypatch.setattr("local_rag.workspace.explorer._project_name_map", lambda _p: {"rag-studio-demo": "Sample handbook"})
    monkeypatch.setattr("local_rag.workspace.explorer.resolve_project_org_context", lambda _p: ("rag-studio-demo", "n1"))
    monkeypatch.setattr(
        "local_rag.workspace.explorer.resolve_project_index",
        lambda _p: ("pgvector", "kb_rag_studio_demo", {"backend": "pgvector", "collection": "kb_rag_studio_demo"}),
    )
    monkeypatch.setattr(
        "local_rag.workspace.explorer.open_dense_store_for_project",
        lambda backend, *, collection, org_id: fake_store,
    )

    listed = list_scope_documents(
        ExplorerListRequest(
            scope_node_id="org-node",
            page=1,
            page_size=20,
            sort_by="source",
            sort_order="asc",
            filters=ExplorerFilters(filter_team="sec"),
        )
    )
    assert listed["total"] == 1
    assert listed["items"][0]["source"] == "lumen-security-faq.md"

    facets = list_scope_facets(scope_node_id="org-node", filters=ExplorerFilters())
    assert {f["value"] for f in facets["facets"]["team"]} == {"ops", "sec"}

    with (
        patch("local_rag.index.bm25_store.rebuild_bm25_from_dense_store", autospec=True) as rebuild_bm25,
        patch("local_rag.workspace.explorer.ensure_project_bm25_dir", return_value=Path("/tmp/bm25-test"), autospec=True),
        patch("local_rag.vectorstore.revision.bump_kb_revision_marker", autospec=True),
        patch("local_rag.index.cache_invalidation.invalidate_kb_caches", autospec=True),
        patch("local_rag.security.erasure_audit.log_erasure_event", autospec=True),
    ):
        deleted = delete_scope_document(
            org_id="rag-studio-demo",
            project_id="rag-studio-demo",
            source="lumen-handbook.md",
        )
    assert deleted["deleted_chunks"] == 1
    fake_store.delete_by_source.assert_called_once_with("lumen-handbook.md", org_id="rag-studio-demo")
    rebuild_bm25.assert_called_once()


def test_metadata_ops_purge_and_retag_use_pgvector(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.org.metadata_ops import purge_project_chunks, retag_project_ids

    fake_store = MagicMock()
    fake_store.wipe_collection.return_value = 3
    fake_store.iter_all_chunks.return_value = [
        (["c1"], ["doc"], [{"source": "lumen-handbook.md", "org_id": "rag-studio-demo"}])
    ]
    fake_store.update_metadatas_batch.return_value = 1

    monkeypatch.setattr("local_rag.org.metadata_ops.resolve_project_org_context", lambda _p: ("rag-studio-demo", "n1"))
    monkeypatch.setattr(
        "local_rag.org.metadata_ops.resolve_project_index",
        lambda _p: ("pgvector", "kb_rag_studio_demo", {"backend": "pgvector", "collection": "kb_rag_studio_demo"}),
    )
    monkeypatch.setattr(
        "local_rag.org.metadata_ops.open_dense_store_for_project",
        lambda backend, *, collection, org_id: fake_store,
    )
    monkeypatch.setattr("local_rag.org.metadata_ops.load_workspace", lambda: SimpleNamespace(nodes=[]))
    monkeypatch.setattr("local_rag.org.metadata_ops.find_workspace_node", lambda _ws, _p: None)
    monkeypatch.setattr("local_rag.org.metadata_ops.ancestor_tags_for_project", lambda _ws, _n: {})
    monkeypatch.setattr("local_rag.workspace.metadata_stale.clear_metadata_stale", lambda _pids: None)

    assert purge_project_chunks("rag-studio-demo") == 3
    fake_store.wipe_collection.assert_called_once_with(org_id="rag-studio-demo")

    retagged = retag_project_ids(["rag-studio-demo"])
    assert retagged == {"chunks_updated": 1}
    fake_store.update_metadatas_batch.assert_called_once()


def test_admin_bm25_rebuild_uses_dense_store_for_pgvector(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.routes.admin_ops import Bm25RebuildRequest, rebuild_bm25_admin

    fake_store = MagicMock()
    monkeypatch.setattr("local_rag.workspace.org.project_ids_for_org", lambda _oid: ["rag-studio-demo"])
    monkeypatch.setattr(
        "local_rag.project.loader.load_manifest",
        lambda _pid: SimpleNamespace(index={"backend": "pgvector", "collection": "kb_rag_studio_demo"}),
    )
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _pid, idx: dict(idx or {}),
    )
    monkeypatch.setattr(
        "local_rag.index.dense.project_store.open_dense_store_for_project",
        lambda backend, *, collection, org_id: fake_store,
    )
    monkeypatch.setattr("local_rag.org.storage.ensure_project_bm25_dir", lambda _o, _p: Path("/tmp/bm25-admin"))
    with (
        patch("local_rag.index.bm25_store.rebuild_bm25_from_dense_store", autospec=True) as rebuild_dense,
        patch("local_rag.vectorstore.bump_kb_revision_marker", autospec=True),
    ):
        res = rebuild_bm25_admin(Bm25RebuildRequest(org_id="rag-studio-demo"), None)

    assert res == {"status": "ok", "org_id": "rag-studio-demo", "rebuilt": ["rag-studio-demo"]}
    rebuild_dense.assert_called_once()
