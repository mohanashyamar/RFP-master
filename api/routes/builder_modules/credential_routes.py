"""Builder credential write routes: create, delete, and connection test."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from api.deps.admin import require_platform_admin
from api.openapi_responses import RESPONSE_403, RESPONSE_404, merge_responses
from api.routes.builder_modules.compat import builder_call
from api.routes.builder_modules.shared import CredentialBody

router = APIRouter()

@router.post("/credentials", responses=RESPONSE_403)
async def post_credential(
    body: CredentialBody,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    meta = builder_call("upsert_credential", 
        label=body.label,
        provider=body.provider,
        api_key=body.api_key,
        base_url=body.base_url,
        credential_id=body.credential_id,
    )
    return {"credential": meta}


@router.delete("/credentials/{credential_id}", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def remove_credential(
    credential_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    if not builder_call("delete_credential", credential_id):
        raise HTTPException(status_code=404, detail="Credential not found.")
    return {"ok": True, "credential_id": credential_id}


@router.post("/credentials/{credential_id}/test", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def test_credential(
    credential_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    from local_rag.design.credentials import get_credential_secret
    from local_rag.design.providers_client import detect_provider, fetch_openai_compatible_models

    cred = get_credential_secret(credential_id)
    if cred is None:
        raise HTTPException(status_code=404, detail="Credential not found")
    base_url = cred.get("base_url") or "https://api.openai.com"
    try:
        models = await fetch_openai_compatible_models(base_url, str(cred.get("api_key", "")))
    except Exception as exc:
        from api.safe_errors import client_safe_message

        raise HTTPException(
            status_code=502,
            detail=client_safe_message(exc, context="credential_test", default="Connection failed."),
        ) from exc
    return {"ok": True, "provider": detect_provider(base_url), "model_count": len(models)}
