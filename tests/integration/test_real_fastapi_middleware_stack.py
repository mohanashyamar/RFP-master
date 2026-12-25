"""Real-stack integration tests for the FastAPI app, middleware, CORS, and schemas.

Exercises api.main.app directly through Starlette/FastAPI TestClient without
mocking internal middleware, routers, or Pydantic validation models.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_security_headers_on_real_app(real_api_client: TestClient) -> None:
    """Every HTTP response must include full hardened security headers."""
    resp = real_api_client.get("/api/health")
    assert resp.status_code in {200, 503}

    headers_lower = {k.lower(): v for k, v in resp.headers.items()}
    assert headers_lower.get("x-content-type-options") == "nosniff"
    assert headers_lower.get("x-frame-options") in {"DENY", "SAMEORIGIN"}
    assert "frame-ancestors 'none'" in headers_lower.get("content-security-policy", "")
    assert "permissions-policy" in headers_lower
    assert headers_lower.get("referrer-policy") is not None
    assert len(headers_lower.get("x-correlation-id", "").strip()) > 0


def test_health_response_payload_structure(real_api_client: TestClient) -> None:
    """Real /api/health endpoint returns valid JSON with status field."""
    resp = real_api_client.get("/api/health")
    assert resp.status_code in {200, 503}
    body = resp.json()
    assert isinstance(body, dict)
    assert "status" in body


def test_cors_preflight_handled_by_real_middleware(real_api_client: TestClient) -> None:
    """CORS middleware must handle OPTIONS preflight without 500 errors."""
    resp = real_api_client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    assert resp.status_code in {200, 204, 400}
    assert resp.status_code < 500


def test_real_pydantic_validation_error_contract(real_api_client: TestClient) -> None:
    """Invalid JSON payloads must return structured 422 responses from real Pydantic schemas."""
    resp = real_api_client.post("/api/auth/login", json={})
    assert resp.status_code == 422
    body = resp.json()
    assert "detail" in body
    assert isinstance(body["detail"], list)
    assert len(body["detail"]) >= 1


def test_unknown_route_returns_clean_404_json(real_api_client: TestClient) -> None:
    """Unknown API paths must return 404 without leaking stack traces."""
    resp = real_api_client.get("/api/__nonexistent_integration_probe__")
    assert resp.status_code == 404
    body = resp.json()
    assert "detail" in body
    assert "Traceback" not in resp.text


def test_openapi_schema_generates_cleanly(real_api_client: TestClient) -> None:
    """Real FastAPI app must build a complete, valid OpenAPI schema across all routers."""
    schema = real_api_client.app.openapi()
    assert isinstance(schema, dict)
    assert "paths" in schema
    assert "/api/health" in schema["paths"]
    assert "/api/auth/login" in schema["paths"]
    assert len(schema["paths"]) >= 20
