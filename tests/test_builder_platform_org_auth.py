"""Org-scoped platform design save authorization."""

from __future__ import annotations

from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from local_rag.design.schema import PlatformDesign


def _minimal_design() -> dict:
    design = PlatformDesign.from_dict(
        {
            "blocks": {
                "vector_store": {"provider": "chroma", "path_template": "projects/_workspace/orgs/{org_id}/vector_db"},
                "structure": {
                    "node_types": ["organization"],
                    "library_types": ["library"],
                    "root_type": "organization",
                    "nodes": [
                        {
                            "id": "org-root",
                            "type": "organization",
                            "display_name": "Acme",
                            "parent_id": None,
                        }
                    ],
                },
                "embedding_default": {"model_id": "BAAI/bge-m3", "source": "offline_catalog"},
                "rerank_default": {"model_id": "BAAI/bge-reranker-v2-m3", "source": "offline_catalog"},
            },
        }
    )
    return design.to_dict()


def test_org_admin_can_put_platform_design_with_org_id() -> None:
    from api.routes.builder import router

    app = FastAPI()
    app.include_router(router)
    with (
        patch("api.routes.builder._require_path_org_admin", return_value="tesla", autospec=True),
        patch("api.routes.builder.validate_platform_design", return_value=[], autospec=True),
        patch("api.routes.builder.save_platform_settings", return_value={"saved": True, "applied": True}, autospec=True),
    ):
        client = TestClient(app)
        response = client.put(
            "/api/builder/platform/design?compile=true&org_id=tesla",
            json={"design": _minimal_design()},
        )
    assert response.status_code == 200
    assert response.json()["saved"] is True


def test_global_platform_design_put_requires_platform_admin() -> None:
    from api.routes.builder import router

    app = FastAPI()
    app.include_router(router)
    with patch("api.routes.builder.require_platform_admin", autospec=True) as platform_admin:
        platform_admin.side_effect = lambda: (_ for _ in ()).throw(
            __import__("fastapi").HTTPException(status_code=403, detail="Platform admin credentials required.")
        )
        client = TestClient(app)
        response = client.put(
            "/api/builder/platform/design?compile=false",
            json={"design": _minimal_design()},
        )
    assert response.status_code == 403


def test_put_platform_design_returns_422_when_models_invalid() -> None:
    from local_rag.compatibility.types import CompatibilityIssue

    from api.routes.builder import router

    app = FastAPI()
    app.include_router(router)
    design = PlatformDesign.from_dict(
        {
            "blocks": {
                "vector_store": {"provider": "chroma"},
                "structure": {"nodes": []},
                "embedding_default": {"model_id": "", "source": "offline_catalog"},
                "rerank_default": {"model_id": "", "source": "offline_catalog"},
            },
        }
    )
    blocking = CompatibilityIssue(
        code="MODEL_NOT_CONFIGURED",
        severity="block",
        message="embedding_default has no model_id selected.",
        remediation="Choose an active embedding and reranker from the catalog.",
    )
    with (
        patch("api.routes.builder._require_path_org_admin", return_value="tesla", autospec=True),
        patch("api.routes.builder.validate_platform_design", return_value=[blocking], autospec=True),
        patch("api.routes.builder.save_platform_design", autospec=True) as save_design,
    ):
        client = TestClient(app)
        response = client.put(
            "/api/builder/platform/design?compile=true&org_id=tesla",
            json={"design": design.to_dict()},
        )
    assert response.status_code == 422
    body = response.json()
    detail = body.get("detail") if isinstance(body.get("detail"), dict) else body
    assert detail.get("saved") is True
    assert detail.get("applied") is False
    assert any(i.get("code") == "MODEL_NOT_CONFIGURED" for i in detail.get("issues", []))
    save_design.assert_called_once()
