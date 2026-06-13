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

from fastapi import APIRouter, Depends, HTTPException

from api.deps.admin import require_platform_admin
from api.deps.org_role import require_api_authenticated
from pydantic import BaseModel, Field

from local_rag.generation.template_registry import PromptTemplate, get_template_registry

router = APIRouter(prefix="/api/prompt-templates", tags=["prompt-templates"])


class SaveTemplateRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=128)
    domain: str = Field(default="general", max_length=32)
    answer_system: str = Field(..., min_length=1)
    user_template: str = Field(..., min_length=1)


@router.get("")
async def list_prompt_templates(
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    items = get_template_registry().list()
    return {
        "templates": [
            {
                "id": t.id,
                "label": t.label,
                "domain": t.domain,
                "is_builtin": t.is_builtin,
            }
            for t in items
        ],
    }


@router.get("/{template_id}", responses=RESPONSE_404)
async def get_prompt_template(template_id: str) -> dict[str, Any]:
    item = get_template_registry().get(template_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return {
        "id": item.id,
        "label": item.label,
        "domain": item.domain,
        "answer_system": item.answer_system,
        "user_template": item.user_template,
        "is_builtin": item.is_builtin,
    }


@router.post("", responses=RESPONSE_403)
async def save_prompt_template(
    req: SaveTemplateRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    registry = get_template_registry()
    template = PromptTemplate(
        id=req.id,
        label=req.label,
        domain=req.domain,
        answer_system=req.answer_system,
        user_template=req.user_template,
        is_builtin=False,
    )
    path = registry.save(template)
    return {"id": template.id, "path": str(path)}


@router.delete("/{template_id}", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def delete_prompt_template(
    template_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    if not get_template_registry().delete(template_id):
        raise HTTPException(status_code=404, detail="Template not found")
    return {"deleted": template_id}
