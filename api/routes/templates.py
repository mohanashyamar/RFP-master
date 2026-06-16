"""Generation prompt template API (not design templates)."""

from __future__ import annotations
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException

from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_request import require_org_path_settings_admin
from api.deps.org_role import require_api_authenticated
from pydantic import BaseModel, Field

from local_rag.generation.template_registry import PromptTemplate, get_template_registry
from local_rag.prompt.config_cache import invalidate_prompt_config_cache

router = APIRouter(prefix="/api/prompt-templates", tags=["prompt-templates"])


class SaveTemplateRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=128)
    domain: str = Field(default="general", max_length=32)
    answer_system: str = Field(..., min_length=1)
    user_template: str = Field(..., min_length=1)
    mcp_instructions: str = Field(default="", max_length=8000)


def _resolved_org_id(
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> str:
    org_id = (x_org_id or "").strip()
    if not org_id:
        raise HTTPException(status_code=400, detail="X-Org-Id header is required.")
    assert_caller_may_access_org(org_id)
    return org_id


@router.get("")
async def list_prompt_templates(
    _: Annotated[None, Depends(require_api_authenticated)],
    org_id: Annotated[str, Depends(_resolved_org_id)],
) -> dict[str, Any]:
    items = get_template_registry().list(org_id)
    return {
        "templates": [
            {
                "id": t.id,
                "label": t.label,
                "domain": t.domain,
                "is_builtin": t.is_builtin,
                "org_id": t.org_id,
            }
            for t in items
        ],
    }


@router.get("/{template_id}", responses=RESPONSE_404)
async def get_prompt_template(
    template_id: str,
    _: Annotated[None, Depends(require_api_authenticated)],
    org_id: Annotated[str, Depends(_resolved_org_id)],
) -> dict[str, Any]:
    item = get_template_registry().get(template_id, org_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return {
        "id": item.id,
        "label": item.label,
        "domain": item.domain,
        "answer_system": item.answer_system,
        "user_template": item.user_template,
        "mcp_instructions": item.mcp_instructions,
        "is_builtin": item.is_builtin,
        "org_id": item.org_id,
    }


@router.post("", responses=RESPONSE_403)
async def save_prompt_template(
    req: SaveTemplateRequest,
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
) -> dict[str, Any]:
    registry = get_template_registry()
    template = PromptTemplate(
        id=req.id,
        label=req.label,
        domain=req.domain,
        answer_system=req.answer_system,
        user_template=req.user_template,
        mcp_instructions=req.mcp_instructions,
        org_id=org_id,
    )
    path = registry.save(template)
    invalidate_prompt_config_cache(org_id=org_id)
    return {"id": template.id, "path": str(path)}


@router.delete("/{template_id}", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def delete_prompt_template(
    template_id: str,
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
) -> dict[str, Any]:
    if not get_template_registry().delete(template_id, org_id=org_id):
        raise HTTPException(status_code=404, detail="Template not found")
    invalidate_prompt_config_cache(org_id=org_id)
    return {"deleted": template_id}
