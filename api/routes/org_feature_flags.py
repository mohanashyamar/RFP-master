"""Platform-admin org feature flag routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_feature_flags_service as features_svc

router = APIRouter(prefix="/api/admin/organizations", tags=["admin", "feature-flags"])


class OrgFeatureFlagsPatchRequest(BaseModel):
    retrieval_rescue_enabled: bool | None = None
    retrieval_audit_mode: Literal["off", "auto", "on"] | None = None
    pii_redaction_enabled: bool | None = None
    metadata_enrichment_enabled: bool | None = None
    quarantine_suspicious: bool | None = None
    mcp_local_inference_required: bool | None = None
    reset_to_platform_defaults: bool = False


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org feature flags.",
        )


@router.get("/{org_id}/features", responses=RESPONSE_ORG_POSTGRES)
async def admin_get_org_features(
    org_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(features_svc.get_org_features, org_id)


@router.patch("/{org_id}/features", responses=RESPONSE_ORG_POSTGRES)
async def admin_patch_org_features(
    org_id: str,
    body: OrgFeatureFlagsPatchRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(
        features_svc.patch_org_features,
        org_id,
        retrieval_rescue_enabled=body.retrieval_rescue_enabled,
        retrieval_audit_mode=body.retrieval_audit_mode,
        pii_redaction_enabled=body.pii_redaction_enabled,
        metadata_enrichment_enabled=body.metadata_enrichment_enabled,
        quarantine_suspicious=body.quarantine_suspicious,
        mcp_local_inference_required=body.mcp_local_inference_required,
        reset_to_platform_defaults=body.reset_to_platform_defaults,
    )
