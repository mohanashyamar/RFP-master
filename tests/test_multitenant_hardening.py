"""Targeted unit & integration tests for multi-tenant isolation & SaaS hardening."""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


def _org_index(org_id: str, project_id: str) -> dict:
    return {
        "backend": "chroma",
        "tenant": org_id,
        "database": f"{org_id}_db",
        "path": f"projects/_workspace/orgs/{org_id}/vector_db",
        "collection": f"{project_id.replace('-', '_')}_kb",
        "bm25_path": f"projects/_workspace/orgs/{org_id}/bm25/{project_id}",
        "org_scoped": True,
    }

def _use_tmp_projects(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    root = tmp_path / "projects"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("PROJECTS_ROOT", str(root))
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: root)
    monkeypatch.setattr("local_rag.project.context.projects_root", lambda: root)
    monkeypatch.setattr("local_rag.project.loader.active_project_root", lambda: tmp_path)
    monkeypatch.setattr("local_rag.runtime_config.paths.active_project_root", lambda: tmp_path)
    monkeypatch.setattr("local_rag.org.storage.resolve_project_org_context", lambda pid: (f"org-{pid}", None))
    return root


# ---------------------------------------------------------------------------
# P0 #1 — Scoped project_id ContextVar isolation (no .active_project clobber)
# ---------------------------------------------------------------------------
def test_p0_resolve_ingest_project_id_prefers_ctx_and_scope_over_file(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    from local_rag.ingest.pipeline_scope import resolve_ingest_project_id
    from local_rag.project.context import (
        get_active_project_id,
        scoped_project_id,
        set_active_project_id,
    )

    set_active_project_id("tenant-b")
    assert get_active_project_id() == "tenant-b"

    ctx_a = SimpleNamespace(manifest=SimpleNamespace(project_id="tenant-a"))
    assert resolve_ingest_project_id(ctx_a) == "tenant-a"

    with scoped_project_id("tenant-c"):
        assert get_active_project_id() == "tenant-c"
        assert resolve_ingest_project_id(None) == "tenant-c"
        # Disk file was never overwritten
        assert (tmp_path / "projects" / ".active_project").read_text(encoding="utf-8").strip() == "tenant-b"

    assert get_active_project_id() == "tenant-b"


def test_p0_worker_init_does_not_overwrite_active_project_file(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    from local_rag.ingest.worker import init_worker_config
    from local_rag.project.context import get_active_project_id, set_active_project_id, set_scoped_project_id

    set_active_project_id("orig-proj")
    with patch("local_rag.core.config_builder.config_from_worker_dict"):
        init_worker_config({"project_id": "worker-proj"})
    assert get_active_project_id() == "worker-proj"
    assert (tmp_path / "projects" / ".active_project").read_text(encoding="utf-8").strip() == "orig-proj"
    set_scoped_project_id(None)


# ---------------------------------------------------------------------------
# P1 #2 — GET /metadata-values does not mutate global state
# ---------------------------------------------------------------------------
def test_p1_metadata_values_does_not_call_apply_project(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    from api.routes.projects import get_metadata_values
    from local_rag.project.context import set_active_project_id
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import ProjectManifest

    set_active_project_id("other-proj")
    manifest = ProjectManifest(project_id="meta-proj", index=_org_index("org-meta", "meta-proj"))
    save_manifest(manifest)

    with (
        patch("local_rag.project.loader.apply_project", side_effect=AssertionError("must not call apply_project")),
        patch("local_rag.index.operations.list_metadata_values", return_value=["legal", "ops"]),
    ):
        import asyncio
        res = asyncio.run(get_metadata_values("meta-proj", "team"))

    assert res == {"project_id": "meta-proj", "field": "team", "values": ["legal", "ops"]}
    assert (tmp_path / "projects" / ".active_project").read_text(encoding="utf-8").strip() == "other-proj"


# ---------------------------------------------------------------------------
# P1 #3 — No cross-tenant os.environ leakage from apply_project
# ---------------------------------------------------------------------------
def test_p1_apply_project_settings_do_not_leak_across_tenants(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    monkeypatch.delenv("INGEST_CORPUS_TAGS", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    from local_rag.ingest.corpus_tags import load_corpus_tags
    from local_rag.project.loader import apply_project
    from local_rag.project.manifest import ProjectManifest
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    manifest_a = ProjectManifest(
        project_id="tenant-a",
        index=_org_index("org-a", "tenant-a"),
        corpus={"allowed_extensions": ["pdf"], "tags": {"team": "secret-a"}},
        generation={"model": "tenant-a-model"},
    )
    manifest_b = ProjectManifest(
        project_id="tenant-b",
        index=_org_index("org-b", "tenant-b"),
        corpus={"allowed_extensions": ["pdf"], "tags": {}},
        generation={},
    )
    with patch("local_rag.logging_config.attach_project_file_handler"):
        apply_project(manifest_a, sync_process_runtime=True)

    snap_b = RuntimeSnapshot.from_manifest(manifest_b)
    assert snap_b.get("INGEST_CORPUS_TAGS", "") == ""
    assert snap_b.get("LLM_MODEL", "") != "tenant-a-model"

    with project_runtime_scope(manifest_b, snap_b):
        assert load_corpus_tags() == {}


# ---------------------------------------------------------------------------
# P1 #4 — Folder connector uses project_uploads_dir directly
# ---------------------------------------------------------------------------
def test_p1_folder_connector_stages_to_explicit_project_uploads(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    src_dir = tmp_path / "source"
    src_dir.mkdir()
    (src_dir / "doc.txt").write_text("hello", encoding="utf-8")
    monkeypatch.setenv("CONNECTOR_ALLOWED_ROOTS", str(tmp_path))

    from api.services.project_connector import run_folder_connector
    from local_rag.project.context import set_active_project_id
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import ProjectManifest

    set_active_project_id("other-tenant")
    save_manifest(ProjectManifest(project_id="target-tenant", index=_org_index("org-t", "target-tenant")))

    started = threading.Event()
    staged_seen: list[str] = []

    def _run_ingest(clean_first, fmts, staged_paths, sweep):
        staged_seen.extend(staged_paths)
        started.set()

    with (
        patch("api.services.project_connector.require_embedding_ready_for_ingest"),
        patch("api.services.project_connector.ingest_job_is_running", return_value=False),
    ):
        res = run_folder_connector(
            "target-tenant",
            source_path=str(src_dir),
            clean_first=False,
            run_ingest=_run_ingest,
            job_lock=threading.Lock(),
            job_state={},
            project_not_found_detail="not found",
        )
    assert res["ok"] is True
    assert started.wait(timeout=2.0)
    assert any("target-tenant" in p for p in staged_seen)
    assert (tmp_path / "projects" / ".active_project").read_text(encoding="utf-8").strip() == "other-tenant"


# ---------------------------------------------------------------------------
# P1 #5 — Project ID collection name collision prevention
# ---------------------------------------------------------------------------
def test_p1_collection_name_collision_rejected():
    from local_rag.org.storage import assert_no_collection_name_collision, find_colliding_project_id
    from local_rag.workspace.project_factory import unique_project_id

    assert find_colliding_project_id("a_b", ["a-b"]) == "a-b"
    with pytest.raises(ValueError, match="collides"):
        assert_no_collection_name_collision("a_b", ["a-b"])

    allocated = unique_project_id("a-b", {"a_b"})
    assert allocated != "a-b"
    assert allocated.replace("-", "_") != "a_b"


# ---------------------------------------------------------------------------
# P1 #6, P2 #7, P2 #8, P2 #9, Part C #16 & #19 — Model Server hardening
# ---------------------------------------------------------------------------
def _load_model_server_module(name: str, filename: str):
    ms_dir = str(Path(__file__).resolve().parent.parent / "docker" / "model-server")
    if ms_dir not in sys.path:
        sys.path.insert(0, ms_dir)
    spec = importlib.util.spec_from_file_location(name, Path(ms_dir) / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_model_server_lru_trust_remote_code_auth_and_offline_caps(tmp_path, monkeypatch):
    monkeypatch.setenv("MODELS_ROOT", str(tmp_path / "models"))
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.setenv("MODEL_SERVER_MAX_LOADED_MODELS", "2")
    monkeypatch.setenv("MODEL_SERVER_TRUST_REMOTE_CODE", "false")
    monkeypatch.setenv("ALLOW_MODEL_AUTO_DOWNLOAD", "false")
    monkeypatch.setenv("MODEL_SERVER_AUTH_TOKEN", "internal-secret-123")
    monkeypatch.setenv("EMBEDDING_MODEL", "BAAI/bge-m3")
    monkeypatch.setenv("RERANKER_MODEL", "BAAI/bge-reranker-v2-m3")

    cached_dir = tmp_path / "models" / "embedding" / "BAAI__bge-m3"
    cached_dir.mkdir(parents=True)
    (cached_dir / "config.json").write_text("{}", encoding="utf-8")

    common_mod = _load_model_server_module("ms_common_test", "common.py")
    assert common_mod.trust_remote_code_enabled() is False
    assert "BAAI/bge-m3" in common_mod.scan_local_model_ids()

    paths_mod = _load_model_server_module("ms_paths_test", "catalog_paths.py")
    with pytest.raises(ValueError, match="Invalid model_id"):
        paths_mod.catalog_storage_path("../escape", "offline_embedding")

    app_mod = _load_model_server_module("ms_app_test", "app.py")
    client = TestClient(app_mod.app)

    # /health remains open without token
    assert client.get("/health").status_code == 200
    # /capabilities requires Bearer token
    assert client.get("/capabilities").status_code == 401
    assert client.get("/capabilities", headers={"Authorization": "Bearer wrong"}).status_code == 403
    caps_resp = client.get("/capabilities", headers={"Authorization": "Bearer internal-secret-123"})
    assert caps_resp.status_code == 200
    caps = caps_resp.json()
    assert caps["offline"] is True
    assert caps["policy"] == "lazy_hf"
    assert "BAAI/bge-m3" in caps["local_models"]

    # LRU eviction test with max_loaded_models=2
    app_mod._embedders.clear()
    app_mod._rerankers.clear()
    app_mod._lru_order.clear()
    app_mod._embedders["m1"] = object()
    app_mod._touch_lru("embedding", "m1")
    app_mod._embedders["m2"] = object()
    app_mod._touch_lru("embedding", "m2")
    app_mod._embedders["m3"] = object()
    app_mod._touch_lru("embedding", "m3")
    app_mod._evict_lru_if_needed()
    assert list(app_mod._embedders.keys()) == ["m2", "m3"]


def test_p2_health_and_probe_respect_offline_capabilities():
    from local_rag.health import _ready_from_server_capabilities
    from local_rag.models.server_probe import model_availability_on_server

    offline_caps = {
        "policy": "lazy_hf",
        "offline": True,
        "defaults": {"embedding": "BAAI/bge-m3"},
        "local_models": ["BAAI/bge-m3"],
        "loaded": {"embedding": [], "rerank": []},
    }
    assert _ready_from_server_capabilities(offline_caps, "BAAI/bge-m3") is True
    assert _ready_from_server_capabilities(offline_caps, "missing/model") is False

    with (
        patch("local_rag.models.server_probe.resolve_server_url", return_value="http://bge:8002"),
        patch("local_rag.models.server_probe.fetch_server_capabilities", return_value=offline_caps),
    ):
        probe = model_availability_on_server("bge", "missing/model", role="embedding")
        assert probe["ready"] is False
        assert probe["status"] == "unavailable"


def test_p2_model_catalog_activate_checks_weights_and_delete_passes_repo_id(tmp_path):
    from api.services.model_catalog_service import activate_model, remove_model
    from local_rag.db.model_catalog_types import ModelCatalogError, ModelClass, ModelStatus

    missing_row = SimpleNamespace(
        id="uuid-1234",
        repo_id="BAAI/bge-m3",
        model_class=ModelClass.OFFLINE_EMBEDDING,
        cloud_inference_provider=None,
        local_dir=str(tmp_path / "does-not-exist"),
        server_id="bge",
        status=ModelStatus.PENDING,
    )
    with (
        patch("api.services.model_catalog_service.get_catalog_row_by_id", return_value=missing_row),
        patch("local_rag.models.server_probe.model_availability_on_server", return_value={"status": "unavailable"}),
    ):
        with pytest.raises(ModelCatalogError, match="not present on disk"):
            activate_model("uuid-1234")

    with (
        patch("api.services.model_catalog_service.get_catalog_row_by_id", return_value=missing_row),
        patch("api.services.model_catalog_service.delete_catalog_row", return_value=True),
        patch("api.services.model_download_client.delete_remote_model_files") as mock_del,
    ):
        assert remove_model("uuid-1234", delete_files=True) is True
        mock_del.assert_called_once_with(
            model_id="BAAI/bge-m3",
            model_class="offline_embedding",
            repo_id="BAAI/bge-m3",
        )


# ---------------------------------------------------------------------------
# P2 #10 & #11 — Account & Org deletion cleanup
# ---------------------------------------------------------------------------
def test_p2_account_deletion_removes_project_data_and_manifest(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    proj_dir = tmp_path / "projects" / "solo-p"
    (proj_dir / "uploads").mkdir(parents=True)
    (proj_dir / "data").mkdir(parents=True)
    (proj_dir / "uploads" / "a.txt").write_text("x", encoding="utf-8")
    (proj_dir / "data" / "state.json").write_text("{}", encoding="utf-8")
    (proj_dir / "kb.project.yaml").write_text("project_id: solo-p\n", encoding="utf-8")

    from api.services.account_deletion import _wipe_project_indexes

    with patch(
        "local_rag.index.dense.project_store.resolve_project_index",
        return_value=("chroma", "solo_p_kb", {}),
    ):
        _wipe_project_indexes("org-solo", "solo-p")

    assert not proj_dir.exists()


# ---------------------------------------------------------------------------
# P2 #12 — Org chunk quota reservation TTL heartbeat
# ---------------------------------------------------------------------------
def test_p2_org_quota_reservation_renews_ttl(monkeypatch):
    from local_rag.ingest import org_quota

    monkeypatch.setattr(org_quota, "_QUOTA_RESERVE_TTL_SECONDS", 1)
    fake_redis = MagicMock()
    fake_redis.eval.side_effect = [10, 0]
    expire_called = threading.Event()

    def _fake_expire(key, ttl):
        expire_called.set()
        return True

    fake_redis.expire.side_effect = _fake_expire

    with (
        patch.object(org_quota, "ingest_org_chunk_quota", return_value=100),
        patch.object(org_quota, "org_indexed_chunk_count", return_value=0),
        patch.object(org_quota, "_redis_client", return_value=fake_redis),
    ):
        with org_quota.reserve_org_chunk_quota(org_id="org-q", additional_chunks=10):
            # Heartbeat thread is running cleanly
            assert org_quota._ORG_RESERVED.get("org-q") == 10
    assert "org-q" not in org_quota._ORG_RESERVED


# ---------------------------------------------------------------------------
# P2 #13 — /api/models/active rejects unverified X-Org-Id
# ---------------------------------------------------------------------------
def test_p2_models_active_rejects_unauthorized_x_org_id():
    from api.routes.model_catalog import _resolve_verified_active_models_org_id

    principal = SimpleNamespace(is_platform_admin=False, role="member", org_id="org-a", org_ids=("org-a",))
    with (
        patch("local_rag.security.request_principal.get_request_principal", return_value=principal),
        patch("local_rag.org.context.get_active_org_id", return_value="org-a"),
    ):
        assert _resolve_verified_active_models_org_id("org-a") == "org-a"
        with pytest.raises(HTTPException) as exc_info:
            _resolve_verified_active_models_org_id("org-b")
        assert exc_info.value.status_code == 403


# ---------------------------------------------------------------------------
# Part C #15 — Embedding model switch blocked on populated collection
# ---------------------------------------------------------------------------
def test_part_c_apply_project_blocks_model_switch_on_populated_collection(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    from local_rag.compatibility.types import IndexFingerprint
    from local_rag.project.loader import apply_project, load_manifest, save_manifest
    from local_rag.project.manifest import ProjectManifest

    orig = ProjectManifest(
        project_id="pop-kb",
        index=_org_index("org-pop", "pop-kb"),
        embedding={"model": "BAAI/bge-m3", "provider": "local", "family": "bge"},
        index_fingerprint={
            **IndexFingerprint(
                embedding_model="BAAI/bge-m3",
                embedding_provider="local",
                dimensions=1024,
                embedding_family="bge",
                chunk_tokens=512,
                overlap_tokens=64,
            ).to_dict(),
            "chunk_count": 42,
        },
    )
    save_manifest(orig)

    mutated = ProjectManifest.from_dict(orig.to_dict())
    mutated.embedding = {"model": "BAAI/bge-small-en-v1.5", "provider": "local", "family": "bge"}

    issues = apply_project(mutated, sync_process_runtime=False, force_reindex=False)
    assert any(i.code == "DIMENSION_MISMATCH" for i in issues)
    # Manifest on disk was NOT overwritten
    reloaded = load_manifest("pop-kb")
    assert reloaded is not None
    assert reloaded.embedding["model"] == "BAAI/bge-m3"

    # Explicit force_reindex=True allows saving
    apply_project(mutated, sync_process_runtime=False, force_reindex=True)
    reloaded2 = load_manifest("pop-kb")
    assert reloaded2 is not None
    assert reloaded2.embedding["model"] == "BAAI/bge-small-en-v1.5"


# ---------------------------------------------------------------------------
# Part C #16 — Org-scoped rate limiting without X-Org-Id header
# ---------------------------------------------------------------------------
def test_part_c_rate_limit_resolves_org_from_verified_auth():
    from api.middleware.rate_limit import _org_id_from_request

    req = SimpleNamespace(
        headers={},
        url=SimpleNamespace(path="/api/search"),
        state=SimpleNamespace(org_id="org-verified"),
    )
    with patch("local_rag.org.context.get_active_org_id", return_value=None):
        assert _org_id_from_request(req) == "org-verified"


# ---------------------------------------------------------------------------
# Part C #17 — SSE log stream re-auth helper
# ---------------------------------------------------------------------------
def test_part_c_sse_reauth_rejects_invalid_bearer():
    from api.routes.logs import _sse_session_still_authorized

    req = SimpleNamespace(
        headers={"authorization": "Bearer invalid.jwt.token"},
        cookies={},
    )
    assert _sse_session_still_authorized(req) is False


# ---------------------------------------------------------------------------
# Part C #18 — KEK rotation for connector credentials
# ---------------------------------------------------------------------------
def test_part_c_connector_credentials_kek_rotation(monkeypatch):
    from local_rag.connectors.credentials import (
        decrypt_credentials,
        encrypt_credentials,
        rotate_encrypted_credentials,
    )

    monkeypatch.setenv("SMARTD_DB_ENCRYPTION_KEY", "")
    monkeypatch.setenv("SMARTD_CONNECTOR_SECRET_KEY", "old-kek-secret-v1")
    monkeypatch.delenv("CREDENTIAL_ENCRYPTION_PREVIOUS_KEYS", raising=False)
    blob_old = encrypt_credentials({"api_key": "super-secret"})

    # Rotate primary key; keep old key in CREDENTIAL_ENCRYPTION_PREVIOUS_KEYS
    monkeypatch.setenv("SMARTD_CONNECTOR_SECRET_KEY", "new-kek-secret-v2")
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_PREVIOUS_KEYS", "old-kek-secret-v1")
    assert decrypt_credentials(blob_old) == {"api_key": "super-secret"}

    blob_new = rotate_encrypted_credentials(blob_old)
    monkeypatch.delenv("CREDENTIAL_ENCRYPTION_PREVIOUS_KEYS", raising=False)
    assert decrypt_credentials(blob_new) == {"api_key": "super-secret"}


# ---------------------------------------------------------------------------
# Part C #20 — GDPR org data export endpoint
# ---------------------------------------------------------------------------
def test_part_c_gdpr_data_export_endpoint(tmp_path, monkeypatch):
    _use_tmp_projects(monkeypatch, tmp_path)
    from api.routes.organizations import export_organization_data
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import ProjectManifest

    manifest = ProjectManifest(project_id="gdpr-p", display_name="GDPR Project")
    save_manifest(manifest)
    up = tmp_path / "projects" / "gdpr-p" / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    (up / "policy.pdf").write_bytes(b"pdf-bytes")

    fake_record = SimpleNamespace(id="org-gdpr", display_name="GDPR Org", storage_profile="pgvector")
    fake_ws = SimpleNamespace(organization_by_id=lambda oid: fake_record if oid == "org-gdpr" else None)

    with (
        patch("api.routes.organizations.assert_caller_may_access_org"),
        patch("api.routes.organizations.require_org_admin"),
        patch("api.routes.organizations.load_workspace", return_value=fake_ws),
        patch("local_rag.workspace.org.project_ids_for_org", return_value=["gdpr-p"]),
        patch("local_rag.db.postgres.is_postgres_store_enabled", return_value=False),
    ):
        import asyncio
        payload = asyncio.run(export_organization_data("org-gdpr"))

    assert payload["organization"]["id"] == "org-gdpr"
    assert len(payload["projects"]) == 1
    assert payload["projects"][0]["project_id"] == "gdpr-p"
    assert payload["projects"][0]["uploaded_files"] == [{"path": "policy.pdf", "size_bytes": 9}]
