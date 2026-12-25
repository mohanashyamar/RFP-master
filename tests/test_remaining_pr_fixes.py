"""Regression tests for remaining PR review items."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.legacy_metadata import normalize_legacy_metadata, repair_chroma_collection
from local_rag.project.loader import clear_manifest_cache, load_manifest, save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.security.document_acl import AclResolutionError, acl_fields_from_node


def test_acl_refuses_to_truncate_reader_list() -> None:
    readers = [f"user-{index:04d}-{'x' * 40}" for index in range(50)]
    node = SimpleNamespace(permissions={"read": readers})
    with pytest.raises(AclResolutionError, match="2048"):
        acl_fields_from_node(node)


def test_manifest_cache_reloads_after_external_edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.delenv("PROJECT_STORE", raising=False)
    clear_manifest_cache()
    manifest = new_project_manifest("cache-kb")
    manifest.display_name = "Before"
    save_manifest(manifest)
    path = projects / "cache-kb" / "kb.project.yaml"
    text = path.read_text(encoding="utf-8").replace("Before", "After")
    path.write_text(text, encoding="utf-8")
    loaded = load_manifest("cache-kb")
    assert loaded is not None
    assert loaded.display_name == "After"
    clear_manifest_cache()


def test_coerce_normalizes_legacy_type_and_absent_in() -> None:
    row = coerce_metadata_row({"type": "PDF", "absent_in": "Vendor A, Vendor B", "source": "a.pdf"})
    assert row["type"] == "pdf"
    assert row["absent_in"] == ["Vendor A", "Vendor B"]


def test_legacy_metadata_normalizer_matches_coerce() -> None:
    row = normalize_legacy_metadata({"type": "XLSX", "absent_in": "A,B"})
    assert row == {"type": "xlsx", "absent_in": ["A", "B"]}


def test_chroma_repair_rewrites_legacy_rows() -> None:
    collection = MagicMock()
    collection.get.return_value = {
        "ids": ["chunk_1"],
        "metadatas": [{"type": "PDF", "absent_in": "Vendor B", "source": "a.pdf"}],
    }
    repair_chroma_collection(collection, cache_key="test-repair")
    collection.update.assert_called_once()
    updated = collection.update.call_args.kwargs["metadatas"][0]
    assert updated["type"] == "pdf"
    assert updated["absent_in"] == ["Vendor B"]


def test_bm25_scores_only_filtered_candidates() -> None:
    from local_rag.index.bm25_store import search_bm25_payload

    bm25 = MagicMock()
    bm25.get_batch_scores.return_value = [1.5]
    payload = {
        "index": bm25,
        "documents": ["keep me", "drop me"],
        "metadatas": [
            {"project_id": "keep", "source": "a.txt"},
            {"project_id": "drop", "source": "b.txt"},
        ],
        "ids": ["1", "2"],
    }
    with patch("local_rag.index.bm25_store.tokenize_for_bm25", return_value=["keep"], autospec=True):
        with patch("local_rag.index.bm25_store.decode_stored_hit", side_effect=lambda doc, meta: (doc, meta), autospec=True):
            results = search_bm25_payload(
                payload,
                query="keep",
                n_results=5,
                where={"project_id": {"$eq": "keep"}},
            )
    bm25.get_scores.assert_not_called()
    bm25.get_batch_scores.assert_called_once()
    assert bm25.get_batch_scores.call_args.args[1] == [0]
    assert len(results) == 1


def test_config_get_masks_secret_values(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.routes import config as config_route

    monkeypatch.setattr(
        config_route,
        "_merged_config_from_disk",
        lambda: {"LLM_API_KEY": "sk-secret", "LLM_MODEL": "demo"},
    )
    masked = config_route.get_config(None)
    assert masked["LLM_API_KEY"] == "***"
    assert masked["LLM_MODEL"] == "demo"


def test_feedback_requires_authentication() -> None:
    from api.main import app

    client = TestClient(app)
    response = client.post("/api/feedback", json={"rating": 1, "query": "hello"})
    assert response.status_code in {401, 403}


def test_legacy_org_header_requires_structure_check() -> None:
    from api.deps.org_request import legacy_org_from_header

    with (
        patch("api.deps.org_request.assert_caller_may_access_org", autospec=True),
        patch("api.deps.org_request.require_org_reader", autospec=True),
        patch(
            "api.deps.org_request.require_org_structure_complete",
            side_effect=HTTPException(status_code=400, detail="incomplete"),
            autospec=True,
        ),
    ):
        with pytest.raises(HTTPException) as exc_info:
            legacy_org_from_header(x_org_id="org-a")
    assert exc_info.value.status_code == 400


def test_ingest_delete_checks_running_job_for_org() -> None:
    from api.services import ingest_file_delete

    with (
        patch.object(ingest_file_delete, "load_manifest", return_value=object(), autospec=True),
        patch.object(ingest_file_delete, "assert_safe_filename", return_value="a.txt", autospec=True),
        patch.object(ingest_file_delete.job_store, "namespace", return_value=({}, MagicMock()), autospec=True),
        patch.object(ingest_file_delete, "ingest_job_is_running", return_value=True, autospec=True) as running,
    ):
        with pytest.raises(HTTPException) as exc_info:
            ingest_file_delete.delete_ingest_file(project_id="kb", filename="a.txt", org_id="org-a")
    assert exc_info.value.status_code == 409
    assert running.call_args.kwargs["org_id"] == "org-a"


def test_ingest_lock_rejects_non_integer_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.ingest.ingest_distributed_lock import ingest_redis_lock

    monkeypatch.setenv("INGEST_REDIS_LOCK", "1")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("INGEST_REDIS_LOCK_TTL_SECONDS", "soon")
    with pytest.raises(ValueError, match="integer"):
        ingest_redis_lock(org_id="org-a", project_id="kb", label="ingest").__enter__()


def test_org_search_raises_on_isolation_error() -> None:
    from api.services.org_query import run_org_search
    from local_rag.org.isolation import OrgIsolationError
    from local_rag.workspace.scoped_search import ScopedSearchOutcome, ScopedSearchSummary

    scope = SimpleNamespace(org_id="org-a", project_ids=["p1", "p2"], scope_node_id="root")
    outcome = ScopedSearchOutcome(
        status="isolation_error",
        message="Scoped search spans multiple organizations.",
        hits=[],
        project_ids=["p1", "p2"],
        summary=ScopedSearchSummary(2, 0, 0, 2),
    )
    with patch("api.services.org_query.execute_scoped_search", return_value=outcome, autospec=True):
        with pytest.raises(OrgIsolationError, match="multiple organizations"):
            run_org_search(scope, query="policy", max_results=3, where=None)


def test_ensure_schema_runs_ddl_before_rls_role(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db import postgres

    calls: list[str] = []

    class FakeConn:
        _last = ""

        def execute(self, statement: str, *_args: object) -> FakeConn:
            calls.append(statement)
            self._last = statement
            return self

        def fetchone(self) -> tuple[object, ...]:
            if "pg_roles" in self._last and "session_user" in self._last:
                # Legacy superuser login: (session_user, rolsuper, rolbypassrls)
                return ("smartd", True, True)
            return (True,)

        def commit(self) -> None:
            calls.append("COMMIT")

    monkeypatch.setattr(postgres, "_schema_ready", False)
    monkeypatch.setattr(postgres, "is_alembic_schema_applied", lambda _conn: True)
    monkeypatch.setattr("local_rag.db.migrate_legacy.migrate_legacy_api_keys", lambda _conn: None)
    monkeypatch.setattr("local_rag.db.migrate_legacy.migrate_legacy_workspace_nodes", lambda _conn: None)
    monkeypatch.setattr("local_rag.db.migrate_legacy.migrate_env_api_keys_to_postgres", lambda _conn: None)
    monkeypatch.setattr("local_rag.db.project_org_repair.repair_project_org_ids", lambda _conn: None)
    monkeypatch.setattr(postgres, "grant_runtime_roles", lambda _conn: calls.append("GRANT"))
    monkeypatch.setattr(
        "local_rag.db.rls.configure_connection_rls",
        lambda _conn, *, bypass_rls, org_id=None: calls.append(f"ROLE:{bypass_rls}"),
    )
    postgres.ensure_schema(FakeConn())
    # ensure_schema now probes session-role privileges before RESET ROLE; nothing else may precede it.
    reset_index = calls.index("RESET ROLE")
    assert all("pg_roles" in statement for statement in calls[:reset_index])
    assert "CREATE TABLE example (id int)" not in calls
    assert calls.index("GRANT") > calls.index("RESET ROLE")
    assert calls.index("ROLE:False") > calls.index("GRANT")


def test_config_put_ignores_masked_secret(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from api.routes import config as config_route

    env_path = tmp_path / ".env"
    env_path.write_text("LLM_API_KEY=sk-real\n", encoding="utf-8")
    monkeypatch.setattr(config_route, "_ENV_PATH", env_path)
    monkeypatch.setattr(config_route, "_log_config_update", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(config_route, "_apply_config_reload", lambda _keys: ([], False))
    written: list[str] = []

    def capture(keys: list[str], updates: dict[str, str]) -> None:
        written.extend(keys)
        assert "LLM_API_KEY" not in updates or updates["LLM_API_KEY"] != "***"

    monkeypatch.setattr(config_route, "_persist_config_updates", capture)
    body = config_route.ConfigUpdate(updates={"LLM_API_KEY": "***"})
    result = config_route.update_config(body, None)
    assert result["status"] == "saved"
    assert written == []


def test_chroma_dense_query_repairs_legacy_metadata() -> None:
    from local_rag.index.dense.chroma_store import ChromaDenseStore
    from local_rag.index.legacy_metadata import reset_legacy_repair_cache

    reset_legacy_repair_cache()
    collection = MagicMock()
    collection.name = "kb"
    collection.get.return_value = {"ids": [], "metadatas": []}
    collection.query.return_value = {
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]],
        "ids": [[]],
    }
    store = ChromaDenseStore(collection, embed_query=lambda _texts: [[0.1, 0.2]])
    with patch("local_rag.index.legacy_metadata.repair_chroma_collection", autospec=True) as repair:
        hits = store.query_by_text("policy", 3, org_id="org-a")
    assert hits == []
    repair.assert_called_once()
    assert collection.query.call_count == 1


def test_qdrant_dense_query_indexes_and_repairs() -> None:
    from local_rag.index.dense.qdrant_store import QdrantDenseStore

    store = QdrantDenseStore(url="http://127.0.0.1:6333", collection="kb", embedding_model="model")
    client = MagicMock()
    client.query_points.return_value = SimpleNamespace(points=[])
    provider = MagicMock()
    provider.embed_query.return_value = [0.1, 0.2]
    with (
        patch.object(store, "_client_instance", return_value=client, autospec=True),
        patch.object(store, "_embedding_provider", return_value=provider, autospec=True),
        patch(
            "local_rag.index.dense.qdrant_client_helpers.ensure_qdrant_payload_indexes",
            autospec=True,
        ) as ensure,
        patch("local_rag.index.legacy_metadata.repair_qdrant_collection", autospec=True) as repair,
    ):
        hits = store.query_by_text("policy", 3, org_id="org-a")
    assert hits == []
    ensure.assert_called_once_with(client, "kb")
    repair.assert_called_once_with(client, "kb")


def test_workspace_delete_checks_running_job_for_org() -> None:
    import asyncio

    from api.routes import workspace

    running = MagicMock(return_value=True)
    with (
        patch("api.services.upload.assert_safe_filename", return_value="a.pdf", autospec=True),
        patch("local_rag.org.context.set_active_org_id", return_value="token", autospec=True),
        patch("local_rag.org.context.reset_active_org_id", autospec=True),
        patch("local_rag.org.isolation.assert_project_in_org", autospec=True),
        patch("api.ingest_jobs.job_store.namespace", return_value=({}, MagicMock()), autospec=True),
        patch("api.ingest_dispatch.ingest_job_is_running", running),
    ):
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(
                workspace.workspace_delete_explorer_document(
                    org_id="org-a",
                    project_id="p1",
                    source="a.pdf",
                )
            )
    assert exc_info.value.status_code == 409
    assert running.call_args.kwargs["org_id"] == "org-a"
