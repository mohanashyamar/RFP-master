"""HTTP API tests for org prompt configuration routes."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.deps.admin import require_platform_admin
from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.main import app


@pytest.fixture
def client() -> TestClient:
    app.dependency_overrides[require_org_path_reader] = lambda: "acme"
    app.dependency_overrides[require_org_path_settings_admin] = lambda: "acme"
    app.dependency_overrides[require_platform_admin] = lambda: None
    with patch("api.middleware.api_key._unauthenticated_mutation_response", return_value=None):
        yield TestClient(app)
    app.dependency_overrides.clear()


def test_get_org_prompt_config_ok(client: TestClient) -> None:
    payload = {
        "org_id": "acme",
        "configured": False,
        "values": {"answer_system": "sys", "mcp_instructions": "mcp"},
        "overrides": {},
        "platform_defaults": {"answer_system": "sys"},
    }
    with patch("api.routes.org_prompt_config._require_postgres"):
        with patch(
            "api.routes.org_prompt_config.prompt_svc.get_org_prompt_config_payload",
            return_value=payload,
        ):
            response = client.get("/api/organizations/acme/prompt-config")
    assert response.status_code == 200
    assert response.json()["values"]["mcp_instructions"] == "mcp"


def test_patch_org_prompt_config_ok(client: TestClient) -> None:
    payload = {
        "org_id": "acme",
        "configured": True,
        "values": {"mcp_instructions": "custom"},
        "overrides": {"mcp_instructions": "custom"},
        "platform_defaults": {},
    }
    with patch("api.routes.org_prompt_config._require_postgres"):
        with patch(
            "api.routes.org_prompt_config.prompt_svc.patch_org_prompt_config",
            return_value=payload,
        ):
            response = client.patch(
                "/api/organizations/acme/prompt-config",
                json={"mcp_instructions": "custom"},
            )
    assert response.status_code == 200
    assert response.json()["overrides"]["mcp_instructions"] == "custom"


def test_list_collection_prompts_ok(client: TestClient) -> None:
    payload = {
        "org_id": "acme",
        "items": [{"corpus_type": "rfp", "label": "RFP", "preamble": "Read carefully."}],
    }
    with patch("api.routes.org_prompt_config._require_postgres"):
        with patch(
            "api.routes.org_prompt_config.prompt_svc.list_collection_prompts",
            return_value=payload,
        ):
            response = client.get("/api/organizations/acme/collection-prompts")
    assert response.status_code == 200
    assert response.json()["items"][0]["corpus_type"] == "rfp"


def test_collection_prompt_test_ok(client: TestClient) -> None:
    payload = {
        "org_id": "acme",
        "corpus_type": "rfp",
        "question": "What is the deadline?",
        "project_id": "lib1",
        "status": "ok",
        "result_count": 2,
        "context_preview": "<document_collection>",
    }
    with patch("api.routes.org_prompt_config._require_postgres"):
        with patch(
            "api.routes.org_prompt_config.prompt_svc.test_collection_prompt",
            return_value=payload,
        ):
            response = client.post(
                "/api/organizations/acme/collection-prompts/rfp/test",
                json={"question": "What is the deadline?", "project_id": "lib1"},
            )
    assert response.status_code == 200
    assert response.json()["context_preview"].startswith("<document_collection>")
