"""Live contract tests. Skipped automatically when no API is running."""

from __future__ import annotations

import os

import httpx
import pytest

from nexus_rag import NexusClient

pytestmark = pytest.mark.contract

BASE_URL = os.getenv("NEXUS_BASE_URL", "http://localhost:8000").rstrip("/")


def _server_up() -> bool:
    try:
        response = httpx.get(f"{BASE_URL}/api/health/live", timeout=1.5)
    except httpx.HTTPError:
        return False
    return response.status_code == 200


@pytest.fixture(scope="module")
def live_client() -> NexusClient:
    if not _server_up():
        pytest.skip(f"No Nexus RAG API at {BASE_URL} (GET /api/health/live)")
    return NexusClient(
        base_url=BASE_URL,
        api_key=os.getenv("NEXUS_API_KEY") or os.getenv("SMARTD_API_KEY"),
        access_token=os.getenv("NEXUS_ACCESS_TOKEN"),
        org_id=os.getenv("NEXUS_ORG_ID", "default"),
        max_retries=1,
    )


def test_live_probe(live_client: NexusClient) -> None:
    assert live_client.live().status == "ok"


def test_ready_probe_returns_payload(live_client: NexusClient) -> None:
    try:
        ready = live_client.ready()
    except Exception as exc:
        # Readiness returns 503 with a JSON body when the stack is degraded.
        status_code = getattr(exc, "status_code", None)
        if status_code == 503:
            return
        raise
    assert ready.status in {"ok", "degraded"}


def test_openapi_lists_sdk_paths(live_client: NexusClient) -> None:
    response = httpx.get(f"{BASE_URL}/openapi.json", timeout=5.0)
    if response.status_code == 404:
        pytest.skip("OpenAPI docs are disabled outside dev mode")
    spec = response.json()
    paths = spec.get("paths") or {}
    assert "/api/health/live" in paths
    assert "/api/projects/{project_id}/search" in paths
    assert "/api/projects/{project_id}/generate" in paths
    assert "/api/projects/{project_id}/ingest/upload" in paths
