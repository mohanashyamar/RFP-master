"""Dev stack port registry and URL derivation."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.runtime.public_urls import (
    apply_ports_to_env_dict,
    build_dev_stack_payload,
    derive_public_url,
    host_ports_from_env,
    public_stack_urls,
    resolve_mcp_public_url,
)


def test_derive_public_url_with_path() -> None:
    assert derive_public_url("localhost", 8081, "/mcp") == "http://localhost:8081/mcp"


def test_apply_ports_rejects_api_chroma_collision() -> None:
    with pytest.raises(ValueError, match="must differ"):
        apply_ports_to_env_dict({"ui": 8080, "api": 8000, "mcp": 8081, "chroma": 8000})


def test_apply_ports_sets_cors_from_ui(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMARTD_PUBLIC_UI_URL", raising=False)
    env = apply_ports_to_env_dict({"ui": 9090, "api": 8000, "mcp": 8081, "chroma": 8100})
    assert env["CORS_ALLOWED_ORIGINS"] == "http://localhost:9090"
    assert env["SMARTD_PUBLIC_MCP_URL"] == "http://localhost:8081/mcp"
    assert env["CHROMA_HOST"] == "chroma"
    assert "EMBEDDING_MODEL" not in env
    assert "RERANKER_MODEL" not in env


def test_public_stack_urls_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SMARTD_PUBLIC_UI_URL", raising=False)
    monkeypatch.delenv("SMARTD_PUBLIC_API_URL", raising=False)
    monkeypatch.delenv("SMARTD_PUBLIC_MCP_URL", raising=False)
    monkeypatch.delenv("SMARTD_PUBLIC_CHROMA_URL", raising=False)
    monkeypatch.setenv("SMARTD_HTTP_PORT", "3000")
    monkeypatch.setenv("SMARTD_API_PORT", "9000")
    monkeypatch.setenv("MCP_HOST_PORT", "9081")
    monkeypatch.setenv("CHROMA_HOST_PORT", "9100")
    monkeypatch.setenv("SMARTD_PUBLIC_HOST", "localhost")
    urls = public_stack_urls()
    assert urls["ui"] == "http://localhost:3000"
    assert urls["api"] == "http://localhost:9000"
    assert urls["mcp"] == "http://localhost:9081/mcp"
    assert urls["chroma"] == "http://localhost:9100"


def test_resolve_mcp_public_url_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_MCP_URL", "http://127.0.0.1:7777/mcp")
    assert resolve_mcp_public_url() == "http://127.0.0.1:7777/mcp"


def test_build_dev_stack_payload_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("CHROMA_HOST", "chroma")
    payload = build_dev_stack_payload()
    assert "public_urls" in payload
    assert "internal_urls" in payload
    assert "worker_backend" in payload
    assert "reachability" in payload
    assert payload["worker_backend"]["chroma_host"] == "chroma"
    assert "model_servers" in payload["worker_backend"]
    assert "model_server_bge_url" not in payload["worker_backend"]
    from local_rag.models.routing import list_known_server_ids

    for server_id in list_known_server_ids():
        assert server_id in payload["worker_backend"]["model_servers"]
        assert server_id in payload["internal_urls"]


def _freeze_security_flags(monkeypatch: pytest.MonkeyPatch, *, dev_mode: bool) -> None:
    from local_rag.runtime.security_flags import freeze_runtime_security_flags, reset_runtime_security_flags_for_tests

    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker" if dev_mode else "prod-docker")
    freeze_runtime_security_flags()


def test_dev_stack_endpoint_dev_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    _freeze_security_flags(monkeypatch, dev_mode=True)
    client = TestClient(app)
    response = client.get("/api/dev/stack")
    assert response.status_code == 200
    body = response.json()
    assert "public_urls" in body
    assert body["ports"]["api"] == host_ports_from_env()["api"]


def test_dev_stack_endpoint_hidden_in_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    _freeze_security_flags(monkeypatch, dev_mode=False)
    monkeypatch.setenv("SMARTD_API_KEY", "test-key-dev-stack")
    client = TestClient(app)
    response = client.get(
        "/api/dev/stack",
        headers={"X-API-Key": "test-key-dev-stack"},
    )
    assert response.status_code == 404


def test_effective_api_base_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.services.org_connection import _effective_api_base

    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "http://localhost:7000")
    assert _effective_api_base("") == "http://localhost:7000"
    assert _effective_api_base("https://proxy.test") == "https://proxy.test"


def test_preflight_skips_reclaim_without_for_compose_up(monkeypatch: pytest.MonkeyPatch) -> None:
    import scripts.dev_stack_preflight as preflight

    monkeypatch.setattr(
        "dev_stack_port_reclaim.reclaim_port",
        lambda port, reclaim_own: "should not run",
    )
    monkeypatch.setattr(
        "dev_stack_port_resolve.is_port_available",
        lambda port, excluded=None: True,
    )
    monkeypatch.setattr(
        "dev_stack_port_resolve.windows_excluded_ports",
        lambda: set(),
    )
    monkeypatch.setenv("SMARTD_HTTP_PORT", "8080")
    monkeypatch.setenv("SMARTD_API_PORT", "8000")
    monkeypatch.setenv("MCP_HOST_PORT", "8081")
    monkeypatch.setenv("CHROMA_HOST_PORT", "8100")
    ports, allocations = preflight.resolve_ports(for_compose_up=False)
    assert ports["api"] == 8000
    assert not any("stopped" in str(a.get("reason", "")) for a in allocations)


def test_port_allocations_json_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    allocs = [{"service": "api", "requested": 8000, "actual": 8001, "reason": "busy"}]
    env = apply_ports_to_env_dict(
        {"ui": 8080, "api": 8001, "mcp": 8081, "chroma": 8100},
        allocations=allocs,
    )
    monkeypatch.setenv("SMARTD_PORT_ALLOCATIONS_JSON", env["SMARTD_PORT_ALLOCATIONS_JSON"])
    payload = build_dev_stack_payload()
    assert payload["allocations"][0]["actual"] == 8001
