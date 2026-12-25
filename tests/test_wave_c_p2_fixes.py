"""Wave C regression tests: the six audited P2 fixes."""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BUILDER_MODULES = ROOT / "api" / "routes" / "builder_modules"
MAX_LINES = 700


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


# ---------------------------------------------------------------- P2-1 builder modularization
def test_p2_1_builder_modules_are_split_and_small() -> None:
    assert _line_count(ROOT / "api" / "routes" / "builder.py") < MAX_LINES
    modules = sorted(BUILDER_MODULES.glob("*.py"))
    assert len(modules) >= 5, "builder routes should be split into cohesive submodules"
    oversized = {p.name: _line_count(p) for p in modules if _line_count(p) >= MAX_LINES}
    assert not oversized, oversized


def test_p2_1_builder_router_keeps_routes_and_facade_exports() -> None:
    from api.routes import builder
    from api.routes.builder import _require_path_org_admin, router

    assert router is builder.router
    paths = {getattr(route, "path", "") for route in router.routes}
    for expected in (
        "/api/builder/blocks",
        "/api/builder/platform/design",
        "/api/builder/libraries/{project_id}/design",
        "/api/builder/libraries/{project_id}/prompts",
        "/api/builder/libraries/{project_id}/generate-preview",
        "/api/builder/credentials/{credential_id}",
        "/api/builder/models",
    ):
        assert expected in paths, expected
    for name in ("load_manifest", "apply_project", "save_library_design", "_prepare_library_design_save"):
        assert hasattr(builder, name), name
    assert callable(_require_path_org_admin)


def test_p2_1_facade_patches_still_reach_moved_handlers() -> None:
    from api.deps.org_scope import require_project_admin_in_org
    from api.routes.builder import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_project_admin_in_org] = lambda: "lib-x"
    with (
        patch("api.routes.builder.load_manifest", return_value=object(), autospec=True) as load_manifest,
        patch("api.routes.builder.apply_project", return_value=[], autospec=True) as apply_project,
        patch("api.routes.builder.resolve_user_status", return_value="ready", autospec=True),
    ):
        response = TestClient(app).post("/api/builder/libraries/lib-x/apply")
    assert response.status_code == 200
    assert response.json()["applied"] is True
    load_manifest.assert_called_once_with("lib-x")
    apply_project.assert_called_once()


# ---------------------------------------------------------------- P2-2 branding
_LEGACY_BRAND = re.compile(r"RAG Studio|SmartD")
_USER_FACING_FILES = (
    "ui/index.html",
    "ui/src/studio/copy.js",
    "ui/src/pages/LoginPage.jsx",
    "ui/src/pages/ForgotPasswordPage.jsx",
    "ui/src/components/VisitorOnboarding.jsx",
    "ui/src/components/auth/SecuritySessionsCard.jsx",
    "ui/src/lib/org-connection-details.js",
    "ui/public/rag-widget.js",
    "api/services/auth_email_service.py",
    "api/services/auth_security_alerts.py",
    "api/services/org_invitation_service.py",
    "api/services/demo_workspace.py",
    "README.md",
)


def test_p2_2_user_facing_surfaces_use_nexus_brand() -> None:
    offenders = [
        rel for rel in _USER_FACING_FILES if _LEGACY_BRAND.search((ROOT / rel).read_text(encoding="utf-8"))
    ]
    assert not offenders, offenders
    assert "Nexus RAG Platform" in (ROOT / "ui" / "index.html").read_text(encoding="utf-8")


def test_p2_2_app_name_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.branding import DEFAULT_APP_NAME, app_display_name
    from local_rag.security.mfa_totp import provisioning_uri

    monkeypatch.delenv("APP_NAME", raising=False)
    assert DEFAULT_APP_NAME == "Nexus RAG Platform"
    assert app_display_name() == "Nexus RAG Platform"
    assert "issuer=Nexus%20RAG%20Platform" in provisioning_uri(secret_b32="JBSWY3DPEHPK3PXP", account="a@b.c")

    monkeypatch.setenv("APP_NAME", "Acme Search")
    assert app_display_name() == "Acme Search"
    assert "issuer=Acme%20Search" in provisioning_uri(secret_b32="JBSWY3DPEHPK3PXP", account="a@b.c")


def test_p2_2_openapi_title_and_mcp_key_use_brand(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.main import app
    from local_rag.org.mcp_snippet import mcp_server_display_key

    monkeypatch.delenv("APP_NAME", raising=False)
    assert app.openapi()["info"]["title"] == "Nexus RAG Platform API"
    assert mcp_server_display_key("Acme Corp", "acme").startswith("Nexus RAG Platform ")


def test_p2_2_internal_identifiers_unchanged() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "smartd-api-cpu:local" in compose
    assert "smartd-postgres-data" in compose


# ---------------------------------------------------------------- P2-3 trial read-only agentic query
@pytest.mark.parametrize(
    "path",
    [
        "/api/projects/demo/agentic/query",
        "/api/projects/demo/search",
        "/api/projects/demo/generate",
        "/api/organizations/demo/query",
    ],
)
def test_p2_3_trial_allows_read_only_query_posts(path: str) -> None:
    from api.middleware.trial_readonly import trial_request_allowed

    assert trial_request_allowed("POST", path)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/projects/demo/agentic/queryx"),
        ("POST", "/api/projects/demo/agentic/settings"),
        ("POST", "/api/projects/demo/agentic/query/extra"),
        ("POST", "/api/projects/demo/ingest/upload"),
        ("POST", "/api/projects/demo/connectors/sync"),
        ("PUT", "/api/projects/demo/agentic/query"),
        ("DELETE", "/api/projects/demo"),
        ("POST", "/api/admin/users"),
        ("POST", "/api/builder/libraries/demo/apply"),
    ],
)
def test_p2_3_trial_still_blocks_mutations(method: str, path: str) -> None:
    from api.middleware.trial_readonly import trial_request_allowed

    assert not trial_request_allowed(method, path)


# ---------------------------------------------------------------- P2-4 sync engine containment
def test_p2_4_connector_upload_path_rejects_sibling_prefix(isolated_projects: Path) -> None:
    from local_rag.connectors.sync_engine import _connector_upload_path

    project_id = "proj-p24"
    connector_id = "conn_a"
    ok = _connector_upload_path(project_id, connector_id, "doc.md")
    base = (isolated_projects / project_id / "uploads" / "connectors" / connector_id).resolve()
    assert ok == base / "doc.md"

    for evil in ("../conn_a_evil/doc.md", "../conn_a_evil/../../outside.md", "/etc/passwd", ".."):
        with pytest.raises(ValueError):
            _connector_upload_path(project_id, connector_id, evil)

    source = (ROOT / "src" / "local_rag" / "connectors" / "sync_engine.py").read_text(encoding="utf-8")
    assert "str(target).startswith(str(base))" not in source
    assert "is_relative_to(base)" in source


# ---------------------------------------------------------------- P2-5 ambiguous basename preview
def _preview_client(project_id: str, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from api.routes import citation_preview

    monkeypatch.setattr(citation_preview, "assert_project_read_access", lambda _pid: None)
    monkeypatch.setattr(citation_preview, "resolve_project_org_context", lambda _pid: ("org-p25", None))
    app = FastAPI()
    app.include_router(citation_preview.router)
    app.dependency_overrides[citation_preview.require_project_reader_in_org] = lambda: project_id
    return TestClient(app)


def test_p2_5_ambiguous_basename_fails_closed_with_409(
    isolated_projects: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id = "proj-p25"
    uploads = isolated_projects / project_id / "uploads"
    (uploads / "team-a").mkdir(parents=True)
    (uploads / "team-b").mkdir(parents=True)
    (uploads / "team-a" / "report.md").write_text("team A report", encoding="utf-8")
    (uploads / "team-b" / "report.md").write_text("team B report", encoding="utf-8")
    (uploads / "team-b" / "unique.md").write_text("unique body", encoding="utf-8")
    client = _preview_client(project_id, monkeypatch)

    ambiguous = client.get(f"/api/projects/{project_id}/documents/report.md/preview")
    assert ambiguous.status_code == 409
    assert "relative path" in str(ambiguous.json()["detail"])

    explicit = client.get(f"/api/projects/{project_id}/documents/team-b/report.md/preview")
    assert explicit.status_code == 200
    assert "team B report" in explicit.json()["text"]

    unique = client.get(f"/api/projects/{project_id}/documents/unique.md/preview")
    assert unique.status_code == 200
    assert "unique body" in unique.json()["text"]

    missing = client.get(f"/api/projects/{project_id}/documents/nope.md/preview")
    assert missing.status_code == 404


# ---------------------------------------------------------------- P2-6 base compose memory defaults
def _default_mib(expr: str) -> int:
    """Default value (MiB) of a compose memory expression such as ${A:-${B:-512M}}."""
    match = re.search(r"(\d+)([MG])\}*\s*$", expr)
    assert match, f"no default in {expr!r}"
    return int(match.group(1)) * (1024 if match.group(2) == "G" else 1)


def test_p2_6_base_compose_defaults_fit_small_hosts() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    limits: dict[str, int] = {}
    current: str | None = None
    for line in text.splitlines():
        svc = re.match(r"^  ([a-z0-9-]+):\s*$", line)
        if svc:
            current = svc.group(1)
        mem = re.search(r"memory:\s*(.+)$", line)
        if mem and current:
            expr = mem.group(1).strip()
            assert expr.startswith("${"), f"{current}: memory limit must be env-overridable"
            limits[current] = _default_mib(expr)
    for svc in ("api", "mcp-gateway", "ingest-worker", "bge", "ui", "postgres", "redis"):
        assert svc in limits, svc
        assert limits[svc] <= 3 * 1024, f"{svc} default {limits[svc]} MiB is too large"
    total = sum(limits.values())
    assert total <= 8 * 1024, f"default memory limits sum to {total} MiB"


def test_wave_c_touched_files_stay_under_700_lines() -> None:
    touched = [
        "api/routes/builder.py",
        "api/routes/citation_preview.py",
        "api/middleware/trial_readonly.py",
        "src/local_rag/connectors/sync_engine.py",
        "api/services/auth_email_service.py",
        "api/services/auth_security_alerts.py",
        "tests/test_wave_c_p2_fixes.py",
        *(str(p.relative_to(ROOT)) for p in BUILDER_MODULES.glob("*.py")),
    ]
    oversized = {rel: _line_count(ROOT / rel) for rel in touched if _line_count(ROOT / rel) >= MAX_LINES}
    assert not oversized, oversized
