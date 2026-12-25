"""Builder model catalog and credential reads."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps.admin import require_platform_admin
from api.deps.org_role import require_api_authenticated, require_platform_or_org_admin
from api.errors import raise_from_exception
from api.openapi_responses import RESPONSE_400, RESPONSE_403, RESPONSE_502, merge_responses
from local_rag.design.credentials import list_credentials
from local_rag.design.models_catalog import list_builder_models, list_live_models
from local_rag.logger import log

router = APIRouter()


@router.get("/models", responses=merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_502))
async def get_models(
    _: Annotated[None, Depends(require_api_authenticated)],
    role: Annotated[str | None, Query()] = None,
    source: Annotated[str, Query()] = "offline",
    credential_id: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    if source == "provider":
        require_platform_admin()
        if not credential_id:
            raise HTTPException(status_code=400, detail="credential_id required for provider source")
        try:
            models = await list_live_models(role=role or "embedding", credential_id=credential_id)
        except Exception as exc:
            log.warning("List live models failed role=%s cred=%s: %s", role, credential_id, exc)
            raise_from_exception(exc, status_code=502)
        return {"models": models, "source": "provider"}
    models = list_builder_models(role=role, source=source)
    return {"models": models, "source": "offline"}


@router.get("/credentials", responses=RESPONSE_403)
async def get_credentials(
    _: Annotated[None, Depends(require_platform_or_org_admin)],
) -> dict[str, Any]:
    return {"credentials": list_credentials()}
