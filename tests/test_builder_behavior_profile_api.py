"""Builder behavior profile assignment routes."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from api.deps.org_role import require_api_authenticated
from api.deps.org_scope import require_project_admin_in_org
from api.main import app


@pytest.fixture
def client() -> TestClient:
    app.dependency_overrides[require_project_admin_in_org] = lambda: "lib1"
    app.dependency_overrides[require_api_authenticated] = lambda: None
    with patch("api.middleware.api_key._unauthenticated_mutation_response", return_value=None, autospec=True):
        yield TestClient(app)
    app.dependency_overrides.clear()


def test_assign_behavior_profile_reference_only(client: TestClient) -> None:
    template = MagicMock()
    template.id = "rfp-mode"
    template.label = "RFP Mode"
    with patch("api.routes.builder.get_template_registry", autospec=True) as registry_mock:
        registry_mock.return_value.get.return_value = template
        with patch("local_rag.org.storage.require_project_org_id", return_value="acme", autospec=True):
            with patch("api.routes.builder.load_library_design", autospec=True) as load_design:
                design = MagicMock()
                design.blocks = {"generator": {}}
                load_design.return_value = design
                with patch("api.routes.builder.save_library_design", autospec=True):
                    with patch("api.routes.builder.load_manifest", return_value=None, autospec=True):
                        response = client.post("/api/builder/libraries/lib1/behavior-profiles/rfp-mode/assign")
    assert response.status_code == 200
    body = response.json()
    assert body["behavior_profile_id"] == "rfp-mode"
    assert body["reference_only"] is True


def test_clear_prompt_overrides_ok(client: TestClient) -> None:
    with patch("api.routes.builder._clear_project_prompt_override_files", autospec=True) as clear_mock:
        with patch("api.routes.builder.load_library_design", return_value=None, autospec=True):
            with patch("api.routes.builder.load_manifest", return_value=None, autospec=True):
                response = client.post("/api/builder/libraries/lib1/prompts/clear-overrides")
    assert response.status_code == 200
    assert response.json()["cleared"] is True
    clear_mock.assert_called_once_with("lib1")
