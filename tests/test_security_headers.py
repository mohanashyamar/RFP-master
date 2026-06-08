"""Security headers middleware tests."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.security_headers import SecurityHeadersMiddleware


def test_security_headers_present() -> None:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    response = TestClient(app).get("/api/health/live")
    assert response.status_code == 200
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
