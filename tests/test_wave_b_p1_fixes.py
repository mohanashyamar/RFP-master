"""Wave B regression tests: audited P1 fixes plus the model no-auto-download guardrail."""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT.parent / "bundle"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- P1-1 roles
def test_p1_1_principal_carries_org_roles_scoped_to_active_org() -> None:
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.security.document_acl import principal_may_read_chunk
    from local_rag.security.request_principal import RequestPrincipal, principal_from_org_roles

    principal = principal_from_org_roles(
        user_id="u-1", email="u1@example.com", org_roles={"org-a": "Org_Admin", "org-b": "member"}
    )
    assert isinstance(principal, RequestPrincipal)
    assert principal.org_role_map() == {"org-a": "org_admin", "org-b": "member"}
    token = set_active_org_id("org-a")
    try:
        assert principal_may_read_chunk(access_mode="restricted", access_read="role:org_admin", principal=principal)
        assert not principal_may_read_chunk(access_mode="restricted", access_read="role:member", principal=principal)
    finally:
        reset_active_org_id(token)
    token = set_active_org_id("org-b")
    try:
        # Role granted only in org-a must not leak into org-b.
        assert not principal_may_read_chunk(access_mode="restricted", access_read="role:org_admin", principal=principal)
        assert principal_may_read_chunk(access_mode="restricted", access_read="role:member", principal=principal)
    finally:
        reset_active_org_id(token)


def test_p1_1_explicit_roles_and_api_key_roles() -> None:
    from local_rag.security.api_key_registry import bind_request_api_key_org_roles
    from local_rag.security.document_acl import principal_may_read_chunk
    from local_rag.security.request_principal import RequestPrincipal

    p = RequestPrincipal(user_id="u", roles=("Reviewer",))
    assert principal_may_read_chunk(access_mode="restricted", access_read="role:reviewer", principal=p)
    bind_request_api_key_org_roles({"org-a": "member"})
    try:
        from local_rag.org.context import reset_active_org_id, set_active_org_id

        token = set_active_org_id("org-a")
        try:
            assert principal_may_read_chunk(access_mode="restricted", access_read="role:member", principal=None)
        finally:
            reset_active_org_id(token)
    finally:
        bind_request_api_key_org_roles(None)
    assert not principal_may_read_chunk(access_mode="restricted", access_read="role:member", principal=None)


def test_p1_1_jwt_principal_construction_includes_org_roles() -> None:
    from local_rag.security import http_request_auth

    claims = MagicMock(user_id="u-9", is_platform_admin=False)
    snapshot = MagicMock(org_roles={"org-x": "org_admin"})
    with (
        patch.object(http_request_auth, "get_user_by_id", return_value=MagicMock(email="x@example.com")),
        patch.object(http_request_auth, "load_user_scope_snapshot", return_value=snapshot),
    ):
        principal = http_request_auth.principal_from_claims(claims)
    assert principal.org_role_map() == {"org-x": "org_admin"}
    assert principal.email == "x@example.com"


# ---------------------------------------------------------------- P1-2 sync
def test_p1_2_dense_mirror_deletes_then_upserts(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.connectors import sync_dense

    store = MagicMock()
    store.delete_by_source.return_value = 2
    monkeypatch.setattr(sync_dense, "_open_store", lambda org_id, project_id: store)
    rows = [("doc.md::chunk::0", "hello", {"source": "doc.md", "page": 1, "tags": ["a"], "skip": None})]
    deleted = sync_dense.apply_dense_upsert_and_deletes(
        org_id="o", project_id="p", removed_doc_names={"doc.md", "gone.md"}, added_rows=rows
    )
    assert deleted == 4
    assert [c.args[0] for c in store.delete_by_source.call_args_list] == ["doc.md", "gone.md"]
    ids, docs, metas = store.upsert_batch.call_args.args
    assert ids == ["doc.md::chunk::0"] and docs == ["hello"]
    assert metas == [{"source": "doc.md", "page": 1, "tags": "['a']"}]


def test_p1_2_dense_skipped_when_backend_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.connectors import sync_dense

    monkeypatch.delenv("CHROMA_HOST", raising=False)
    monkeypatch.setattr(sync_dense, "_backend_configured", lambda backend: False)
    monkeypatch.setattr(
        "local_rag.index.dense.project_store.resolve_project_index",
        lambda project_id: ("chroma", "coll", {}),
    )
    assert sync_dense.apply_dense_upsert_and_deletes(
        org_id="o", project_id="p", removed_doc_names={"a.md"}, added_rows=[]
    ) == 0


def test_p1_2_in_process_lock_blocks_concurrent_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.connectors.sync_lock import ConnectorSyncBusy, connector_sync_lock

    monkeypatch.delenv("REDIS_URL", raising=False)
    entered = threading.Event()
    release = threading.Event()

    def holder() -> None:
        with connector_sync_lock(org_id="o", project_id="p", connector_id="c1"):
            entered.set()
            release.wait(5)

    t = threading.Thread(target=holder)
    t.start()
    assert entered.wait(5)
    try:
        with pytest.raises(ConnectorSyncBusy):
            with connector_sync_lock(org_id="o", project_id="p", connector_id="c1"):
                pass
        with connector_sync_lock(org_id="o", project_id="p", connector_id="other"):
            pass
    finally:
        release.set()
        t.join(5)
    with connector_sync_lock(org_id="o", project_id="p", connector_id="c1"):
        pass


def test_p1_2_redis_lock_uses_set_nx_and_releases(monkeypatch: pytest.MonkeyPatch) -> None:
    import redis

    from local_rag.connectors.sync_lock import ConnectorSyncBusy, connector_sync_lock

    client = MagicMock()
    client.set.return_value = True
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(redis, "from_url", lambda *a, **k: client)
    with connector_sync_lock(org_id="o", project_id="p", connector_id="c-redis"):
        pass
    assert client.set.call_args.kwargs["nx"] is True
    assert client.set.call_args.args[0] == "connector:sync:lock:o:p:c-redis"
    client.eval.assert_called_once()

    client.set.return_value = False
    with pytest.raises(ConnectorSyncBusy):
        with connector_sync_lock(org_id="o", project_id="p", connector_id="c-redis"):
            pass


def test_p1_2_sync_engine_calls_dense_and_lock() -> None:
    src = (ROOT / "src/local_rag/connectors/sync_engine.py").read_text()
    assert src.count("apply_dense_upsert_and_deletes(") == 2
    assert "connector_sync_lock(" in src


# ---------------------------------------------------------------- P1-3 BM25 source filter
def test_p1_3_agentic_source_filter_uses_eq_operator() -> None:
    from local_rag.index.types import SearchResult
    from local_rag.retrieval.agentic.tools import AgenticToolRegistry

    seen: list[dict | None] = []

    def fake_search(query: str, top_k: int, where: dict | None) -> list[SearchResult]:
        seen.append(where)
        return []

    registry = AgenticToolRegistry(org_id="o", search_fn=fake_search)
    registry.search_passages("pricing", doc_filter="policy.md")
    registry.fetch_document_section("policy.md", "Scope")
    assert seen[0] == {"source": {"$eq": "policy.md"}}
    assert seen[1] is None  # documented fallback: broaden, then substring-match the source
    assert seen[2] == {"source": {"$eq": "policy.md"}}


def test_p1_3_bm25_accepts_eq_and_bare_scalar_filters() -> None:
    from local_rag.index.bm25_store import _metadata_matches_where

    meta = {"source": "policy.md"}
    assert _metadata_matches_where(meta, {"source": {"$eq": "policy.md"}})
    assert _metadata_matches_where(meta, {"source": "policy.md"})
    assert not _metadata_matches_where(meta, {"source": {"$eq": "other.md"}})
    assert not _metadata_matches_where(meta, {"source": "other.md"})


# ---------------------------------------------------------------- P1-5 preview
def test_p1_5_preview_cap_configurable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from fastapi import HTTPException

    from api.routes import citation_preview

    f = tmp_path / "a.pdf"
    f.write_bytes(b"x" * 2048)
    monkeypatch.delenv("PDF_PREVIEW_MAX_BYTES", raising=False)
    assert citation_preview._preview_max_bytes() == 25 * 1024 * 1024
    citation_preview._enforce_preview_size_cap(f)
    monkeypatch.setenv("PDF_PREVIEW_MAX_BYTES", "1024")
    with pytest.raises(HTTPException) as exc:
        citation_preview._enforce_preview_size_cap(f)
    assert exc.value.status_code == 413


def test_p1_5_preview_extraction_never_uses_docling(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from local_rag.ingest import pdf_layout
    from local_rag.ingest.pdf_layout_backends import extract_pdf_preview_page

    calls: list[str | None] = []
    real = pdf_layout.extract_pdf_layout

    def spy(path, *, backend=None, page_numbers=None):
        calls.append(backend)
        assert backend != "docling"
        return real(path, backend=backend, page_numbers=page_numbers)

    monkeypatch.setattr(pdf_layout, "extract_pdf_layout", spy)
    layout = extract_pdf_preview_page(tmp_path / "missing.pdf", 1)
    assert "docling" not in calls
    assert layout.backend in {"pdfplumber", "fitz", "pypdf", "fallback"}
    assert "extract_pdf_layout" not in (ROOT / "api/routes/citation_preview.py").read_text()


# ---------------------------------------------------------------- P1-8 widget CORS
def test_p1_8_widget_cors_scoped_to_v1(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.testclient import TestClient

    from api.middleware.widget_cors import WidgetCorsMiddleware

    monkeypatch.setenv("WIDGET_CORS_ALLOWED_ORIGINS", "https://embed.example.com")
    app = FastAPI()

    @app.post("/v1/chat/completions")
    def chat() -> dict:
        return {"ok": True}

    @app.get("/api/admin")
    def admin() -> dict:
        return {"ok": True}

    app.add_middleware(CORSMiddleware, allow_origins=["https://admin.example.com"], allow_credentials=True)
    app.add_middleware(WidgetCorsMiddleware)
    client = TestClient(app)

    pre = client.options(
        "/v1/chat/completions",
        headers={
            "Origin": "https://embed.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == "https://embed.example.com"
    assert "access-control-allow-credentials" not in pre.headers

    res = client.post("/v1/chat/completions", headers={"Origin": "https://embed.example.com"})
    assert res.headers["access-control-allow-origin"] == "https://embed.example.com"

    admin_res = client.get("/api/admin", headers={"Origin": "https://embed.example.com"})
    assert admin_res.headers.get("access-control-allow-origin") != "https://embed.example.com"

    denied = client.post("/v1/chat/completions", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in denied.headers


def test_p1_8_edge_nginx_preserves_forwarded_proto() -> None:
    conf = BUNDLE / "deploy/edge/nginx.conf"
    if not conf.is_file():
        pytest.skip("bundle edge nginx.conf not present")
    text = conf.read_text()
    assert "map $http_x_forwarded_proto $forwarded_proto" in text
    assert "proxy_set_header X-Forwarded-Proto $forwarded_proto;" in text
    assert "proxy_set_header X-Forwarded-Proto $scheme;" not in text


# ---------------------------------------------------------------- P1-6 backups
def test_p1_6_backup_and_restore_hardening() -> None:
    backup = BUNDLE / "deploy/backup-postgres.sh"
    restore = BUNDLE / "deploy/restore-postgres.sh"
    if not backup.is_file():
        pytest.skip("bundle deploy scripts not present")
    b = backup.read_text()
    r = restore.read_text()
    assert 'BACKUP_RETENTION_DAYS:-4' in b
    assert "preflight_free_disk" in b and "BACKUP_MIN_FREE_MB:-2048" in b and "BACKUP_MIN_FREE_PERCENT:-15" in b
    assert "backup_chroma_archive" in b and "rfp-chroma-" in b
    assert "--no-acl" not in b
    assert "--no-acl" not in r
    assert "reapply_runtime_grants" in r
    for role in ("smartd_runtime", "smartd_app", "smartd_admin"):
        assert role in r


def test_p1_6_backup_preflight_fails_when_threshold_too_high(tmp_path: Path) -> None:
    import subprocess

    backup = BUNDLE / "deploy/backup-postgres.sh"
    if not backup.is_file():
        pytest.skip("bundle deploy scripts not present")
    env = {**os.environ, "BACKUP_DIR": str(tmp_path), "BACKUP_MIN_FREE_PERCENT": "101"}
    proc = subprocess.run(["bash", str(backup)], env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode != 0
    assert "insufficient free disk" in proc.stderr


# ---------------------------------------------------------------- P1-7 memory limits
def test_p1_7_prod_slim_memory_limits_fit_8gb_host() -> None:
    path = BUNDLE / "docker-compose.prod-slim.yml"
    if not path.is_file():
        pytest.skip("bundle compose not present")
    import re

    text = path.read_text()
    limits: dict[str, int] = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^  ([a-z0-9-]+):\s*$", line)
        if m:
            current = m.group(1)
        m = re.search(r"memory:\s*(?:\$\{[A-Z_]+:-)?(\d+)([MG])",
                      line)
        if m and current:
            value = int(m.group(1)) * (1024 if m.group(2) == "G" else 1)
            limits[current] = value
    for svc in ("api", "ui", "ingest-worker", "mcp-gateway", "bge", "chroma", "redis", "postgres"):
        assert svc in limits, f"{svc} has no memory limit"
    total = sum(limits.values())
    assert total <= 7 * 1024, f"memory limits sum to {total} MiB"


# ---------------------------------------------------------------- P1-9 no auto download
def test_p1_9_guard_defaults_to_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.runtime import model_download_guard as guard

    monkeypatch.delenv("ALLOW_MODEL_AUTO_DOWNLOAD", raising=False)
    for name in guard.OFFLINE_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    assert guard.model_auto_download_allowed() is False
    assert guard.enforce_model_download_policy() is True
    for name in guard.OFFLINE_ENV_VARS:
        assert os.environ[name] == "1"
    assert os.environ["HF_HUB_DISABLE_TELEMETRY"] == "1"
    assert guard.local_files_only() is True
    with pytest.raises(guard.ModelDownloadDisabledError, match="ALLOW_MODEL_AUTO_DOWNLOAD=true"):
        guard.require_local_model("cross-encoder/definitely-not-cached-xyz")


def test_p1_9_guard_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.runtime import model_download_guard as guard

    monkeypatch.setenv("ALLOW_MODEL_AUTO_DOWNLOAD", "true")
    assert guard.enforce_model_download_policy() is False
    assert guard.local_files_only() is False
    guard.require_local_model("any/model")


def test_p1_9_local_directory_counts_as_cached(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from local_rag.runtime import model_download_guard as guard

    monkeypatch.delenv("ALLOW_MODEL_AUTO_DOWNLOAD", raising=False)
    model_dir = tmp_path / "BAAI__bge-m3"
    model_dir.mkdir()
    (model_dir / "config.json").write_text("{}")
    assert guard.is_model_cached_locally(str(model_dir))
    guard.require_local_model(str(model_dir))


def test_p1_9_docling_skipped_when_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.ingest.pdf_layout import detect_pdf_layout_backend
    from local_rag.runtime import model_download_guard as guard

    monkeypatch.delenv("ALLOW_MODEL_AUTO_DOWNLOAD", raising=False)
    monkeypatch.setattr(guard, "docling_artifacts_available", lambda: False)
    assert detect_pdf_layout_backend() != "docling"


def test_p1_9_model_server_blocks_downloads_by_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MODELS_ROOT", str(tmp_path / "models"))
    monkeypatch.setenv("LOCAL_MODELS_DIR", str(tmp_path / "local"))
    monkeypatch.delenv("ALLOW_MODEL_AUTO_DOWNLOAD", raising=False)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    ms = ROOT / "docker/model-server"
    _load_module("catalog_paths", ms / "catalog_paths.py")
    common = _load_module("common", ms / "common.py")
    catalog = _load_module("catalog_download", ms / "catalog_download.py")

    def fail_download(job) -> None:
        raise AssertionError("download attempted")

    monkeypatch.setattr(catalog, "_run_snapshot_download", fail_download)
    assert common.download_on_start_enabled() is False
    assert common.enforce_model_download_policy() is True
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    with pytest.raises(RuntimeError, match="ALLOW_MODEL_AUTO_DOWNLOAD=false"):
        catalog.ensure_local_weights("BAAI/bge-small-en-v1.5", "embedding")
    with pytest.raises(RuntimeError, match="ALLOW_MODEL_AUTO_DOWNLOAD=false"):
        catalog.start_catalog_download("m", "BAAI/bge-m3", str(tmp_path / "x"))


def test_p1_9_env_and_compose_defaults() -> None:
    env_example = (ROOT / ".env.example").read_text()
    assert "ALLOW_MODEL_AUTO_DOWNLOAD=false" in env_example
    assert "HF_HUB_OFFLINE=1" in env_example
    slim = BUNDLE / "docker-compose.prod-slim.yml"
    if slim.is_file():
        text = slim.read_text()
        assert "ALLOW_MODEL_AUTO_DOWNLOAD: ${ALLOW_MODEL_AUTO_DOWNLOAD:-false}" in text
        assert 'HF_HUB_OFFLINE: "1"' in text
        assert 'MODEL_SERVER_DOWNLOAD_ON_START: "false"' in text
