"""Organization-scoped AI behavior (prompt) configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.constants import DOCUMENT_TYPE_NOT_FOUND
from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.deps.postgres_store import require_org_postgres_store
from api.openapi_responses import (
    RESPONSE_400,
    RESPONSE_DOCUMENT_TYPE_NOT_FOUND,
    RESPONSE_ORG_POSTGRES,
    merge_responses,
)
from api.services import org_prompt_config_service as prompt_svc

RESPONSE_ORG_POSTGRES_WRITE = merge_responses(RESPONSE_ORG_POSTGRES, RESPONSE_400)


router = APIRouter(
    prefix="/api/organizations",
    tags=["organizations", "prompt-config"],
    responses=RESPONSE_ORG_POSTGRES_WRITE,
)

RESPONSE_PROMPT_NOT_FOUND = merge_responses(
    RESPONSE_ORG_POSTGRES,
    RESPONSE_DOCUMENT_TYPE_NOT_FOUND,
)


class OrgPromptPatchRequest(BaseModel):
    answer_system: str | None = None
    user_template: str | None = None
    mcp_instructions: str | None = None
    rerank_instruction: str | None = Field(default=None, max_length=500)
    context_profile: str | None = None
    reset_to_platform_defaults: bool = False


class CollectionPromptBody(BaseModel):
    corpus_type: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z0-9_-]+$")
    label: str = Field(..., min_length=1, max_length=128)
    preamble: str = Field(default="", max_length=2000)
    rerank_instruction: str = Field(default="", max_length=500)


class CollectionPromptTestBody(BaseModel):
    question: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    max_results: int = Field(default=5, ge=1, le=20)


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/prompt-config")
async def get_org_prompt_config(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    return await asyncio.to_thread(prompt_svc.get_org_prompt_config_payload, org_id)


@router.patch("/{org_id}/prompt-config", responses=RESPONSE_ORG_POSTGRES_WRITE)
async def patch_org_prompt_config(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    body: OrgPromptPatchRequest,
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            prompt_svc.patch_org_prompt_config,
            org_id,
            answer_system=body.answer_system,
            user_template=body.user_template,
            mcp_instructions=body.mcp_instructions,
            rerank_instruction=body.rerank_instruction,
            context_profile=body.context_profile,
            reset_to_platform_defaults=body.reset_to_platform_defaults,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/prompt-config")
async def delete_org_prompt_config(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    return await asyncio.to_thread(prompt_svc.delete_org_prompt, org_id)


@router.get("/{org_id}/collection-prompts")
async def list_collection_prompts(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    return await asyncio.to_thread(prompt_svc.list_collection_prompts, org_id)


@router.post("/{org_id}/collection-prompts", responses=RESPONSE_ORG_POSTGRES_WRITE)
async def create_collection_prompt(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    body: CollectionPromptBody,
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            prompt_svc.put_collection_prompt,
            org_id,
            corpus_type=body.corpus_type,
            label=body.label,
            preamble=body.preamble,
            rerank_instruction=body.rerank_instruction,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.get("/{org_id}/collection-prompts/{corpus_type}", responses=RESPONSE_PROMPT_NOT_FOUND)
async def get_collection_prompt(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    corpus_type: str,
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    row = await asyncio.to_thread(prompt_svc.get_collection_prompt, org_id, corpus_type)
    if row is None:
        raise HTTPException(status_code=404, detail=DOCUMENT_TYPE_NOT_FOUND)
    return row


@router.put("/{org_id}/collection-prompts/{corpus_type}", responses=RESPONSE_ORG_POSTGRES_WRITE)
async def put_collection_prompt(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    corpus_type: str,
    body: CollectionPromptBody,
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    if body.corpus_type != corpus_type:
        raise HTTPException(status_code=400, detail="corpus_type in path and body must match")
    try:
        return await asyncio.to_thread(
            prompt_svc.put_collection_prompt,
            org_id,
            corpus_type=body.corpus_type,
            label=body.label,
            preamble=body.preamble,
            rerank_instruction=body.rerank_instruction,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/collection-prompts/{corpus_type}", responses=RESPONSE_PROMPT_NOT_FOUND)
async def delete_collection_prompt(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    corpus_type: str,
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    deleted = await asyncio.to_thread(prompt_svc.delete_collection_prompt, org_id, corpus_type)
    if not deleted:
        raise HTTPException(status_code=404, detail=DOCUMENT_TYPE_NOT_FOUND)
    return {"deleted": corpus_type}


@router.post("/{org_id}/collection-prompts/{corpus_type}/test", responses=RESPONSE_ORG_POSTGRES_WRITE)
async def test_collection_prompt(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    corpus_type: str,
    body: CollectionPromptTestBody,
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            prompt_svc.test_collection_prompt,
            org_id,
            corpus_type,
            question=body.question,
            project_id=body.project_id,
            max_results=body.max_results,
        )
    except ValueError as exc:
        _handle_value_error(exc)
