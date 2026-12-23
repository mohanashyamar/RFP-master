"""Environment API exposes Chroma HTTP deployment metadata."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app
from local_rag.runtime.chroma_status import chroma_deployment_info


def test_chroma_deployment_info_unconfigured(monkeypatch) -> None:
    monkeypatch.delenv("CHROMA_HOST", raising=False)
    info = chroma_deployment_info()
    assert info["configured"] is False
    assert info["endpoint"] == ""
    assert info["reachable"] is False
    assert info["mode"] == "http_server"


def test_chroma_deployment_info_configured(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma.internal")
    monkeypatch.setenv("CHROMA_PORT", "9000")
    monkeypatch.delenv("CHROMA_SSL", raising=False)
    info = chroma_deployment_info()
    assert info["configured"] is True
    assert info["endpoint"] == "http://chroma.internal:9000"
    assert info["host"] == "chroma.internal"
    assert info["port"] == "9000"


def test_capabilities_requires_authentication() -> None:
    client = TestClient(app)
    response = client.get("/api/environment/capabilities")
    assert response.status_code in {401, 403}


def test_capabilities_includes_chroma(monkeypatch) -> None:
    import asyncio

    from api.routes.environment import get_capabilities

    monkeypatch.setenv("CHROMA_HOST", "localhost")
    monkeypatch.setenv("CHROMA_PORT", "8000")
    body = asyncio.run(get_capabilities(None))
    assert "chroma" in body
    assert body["chroma"]["mode"] == "http_server"
    assert body["chroma"]["host"] == "localhost"
    assert "pgvector" in body
    assert "active_backend" in body
