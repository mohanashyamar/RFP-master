"""
api/routes/builder.py
---------------------
RAG Builder — platform/library design CRUD, compile, models, credentials.
"""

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


import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from api.errors import ErrorCode, problem_detail, raise_from_exception
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import require_api_authenticated, require_org_admin, require_org_reader
from api.deps.org_scope import require_project_member_in_org, require_project_reader_in_org

from local_rag.design.compiler import compile_all, compile_library, compile_platform
from local_rag.logger import log
from local_rag.design.credentials import delete_credential, list_credentials, upsert_credential
from local_rag.design.loader import (
    load_library_design,
    load_platform_design,
    save_library_design,
    save_platform_design,
)
from local_rag.design.models_catalog import list_builder_models, list_live_models
from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.design.pipeline_topology import execution_order_payload
from local_rag.design.pipeline_generation import generation_status_payload
from local_rag.design.versioning import format_design_etag, resolve_expected_version
from local_rag.design.validator import validate_library_design, validate_platform_design
from local_rag.compatibility import resolve_user_status
from local_rag.generation.prompts import load_prompt_file, save_prompt_file
from local_rag.generation.template_registry import get_template_registry
from local_rag.project.loader import apply_project, load_manifest

from api.builder_schemas import LibraryDesignBody
from api.services.builder_design_version import apply_design_version_for_save, design_conflict_detail
from api.services.builder_save import (
    reset_library_settings,
    reset_platform_settings,
    resolved_models_payload,
    save_library_settings,
    save_platform_settings,
)

router = APIRouter(prefix="/api/builder", tags=["builder"])

PROMPT_ANSWER_SYSTEM_FILE = "answer_system.md"
PROMPT_USER_TEMPLATE_FILE = "user_template.md"


def _clear_project_prompt_override_files(project_id: str) -> None:
    from local_rag.generation.prompts import project_prompts_dir

    directory = project_prompts_dir(project_id)
    for name in (PROMPT_ANSWER_SYSTEM_FILE, PROMPT_USER_TEMPLATE_FILE):
        path = directory / name
        if path.is_file():
            path.unlink()


def _invalidate_library_prompt_cache(project_id: str) -> None:
    from local_rag.prompt.config_cache import invalidate_prompt_config_cache

    try:
        from local_rag.org.storage import require_project_org_id

        oid = require_project_org_id(project_id)
        invalidate_prompt_config_cache(org_id=oid, project_id=project_id)
    except Exception:
        invalidate_prompt_config_cache(project_id=project_id)


def _behavior_profile_id_for_library(project_id: str, manifest: Any | None) -> str:
    if manifest is not None:
        value = str((manifest.generation or {}).get("behavior_profile_id", "") or "").strip()
        if value:
            return value
    design = load_library_design(project_id, create_if_missing=False)
    if design is None:
        return ""
    generator = dict((design.blocks or {}).get("generator") or {})
    return str(generator.get("behavior_profile_id", "") or "").strip()

BLOCK_METADATA = [
    {
        "id": "vector_store",
        "label": "Search database",
        "palette": "platform",
        "description": "Where vectors and keyword indexes are stored.",
    },
    {
        "id": "structure",
        "label": "Organization structure",
        "palette": "platform",
        "description": "Divisions, teams, and document libraries.",
    },
    {
        "id": "embedding_default",
        "label": "Indexing model",
        "palette": "platform",
        "description": "Default embedding model for new libraries.",
    },
    {
        "id": "rerank_default",
        "label": "Reranking model",
        "palette": "platform",
        "description": "Default reranker for search results.",
    },
    {
        "id": "credentials",
        "label": "API credentials",
        "palette": "platform",
        "description": "Keys for online model providers.",
    },
    {
        "id": "ingest",
        "label": "Sources",
        "palette": "library",
        "description": "Upload and folder sync.",
    },
    {
        "id": "chunk",
        "label": "Chunking",
        "palette": "library",
        "description": "Passage size and PDF handling.",
    },
    {
        "id": "retrieve",
        "label": "Search",
        "palette": "library",
        "description": "Hybrid retrieval, query expansion, and filters.",
    },
    {
        "id": "generator",
        "label": "Generator",
        "palette": "library",
        "description": "LLM answer synthesis, prompts, and model settings.",
    },
    {
        "id": "connect",
        "label": "Connect",
        "palette": "library",
        "description": "MCP and export for assistants.",
    },
]


class PlatformDesignBody(BaseModel):
    design: dict[str, Any]


class DesignSnapshotBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)


class CredentialBody(BaseModel):
    label: str = Field(..., min_length=1)
    provider: str = Field(..., min_length=1)
    api_key: str = Field(..., min_length=1)
    base_url: str | None = None
    credential_id: str | None = None


class PromptsBody(BaseModel):
    answer_system: str = ""
    user_template: str = "{{context}}\n\nQuestion: {{question}}"
    mcp_instructions: str = ""
    behavior_profile_id: str | None = None
    clear_prompt_overrides: bool = False


class GeneratePreviewBody(BaseModel):
    question: str = Field(..., min_length=1)
    max_results: int = Field(default=5, ge=1, le=20)


class OrgInferenceSecretsBody(BaseModel):
    jina_api_key: str | None = None
    cohere_api_key: str | None = None


def _require_path_org_admin(org_id: str) -> str:
    oid = (org_id or "").strip()
    if not oid:
        raise HTTPException(status_code=400, detail="Organization id is required.")
    assert_caller_may_access_org(oid)
    require_org_admin(oid)
    return oid


def _require_platform_design_writer(org_id: str | None) -> None:
    oid = (org_id or "").strip()
    if oid:
        _require_path_org_admin(oid)
        return
    require_platform_admin()


def _issues_payload(issues: list) -> list[dict[str, str]]:
    return [
        {
            "code": i.code,
            "severity": i.severity,
            "message": i.message,
            "remediation": i.remediation,
        }
        for i in issues
    ]


def _raise_design_version_conflict(
    stored: LibraryDesign | PlatformDesign,
    *,
    if_match: str | None,
    incoming: LibraryDesign | PlatformDesign,
) -> None:
    expected = resolve_expected_version(
        if_match=if_match,
        body_version=int(incoming.design_version),
    )
    raise HTTPException(
        status_code=409,
        detail={
            "code": ErrorCode.CONFLICT.value,
            "detail": "Design was modified in another session. Reload or overwrite.",
            **design_conflict_detail(stored, expected),
        },
    )


def _prepare_platform_design_save(
    org_id: str | None,
    incoming: PlatformDesign,
    *,
    if_match: str | None,
    force: bool,
) -> PlatformDesign:
    stored = load_platform_design(org_id=org_id)
    try:
        return apply_design_version_for_save(stored, incoming, if_match=if_match, force=force)
    except ValueError:
        _raise_design_version_conflict(stored, if_match=if_match, incoming=incoming)
    return incoming


def _prepare_library_design_save(
    project_id: str,
    incoming: LibraryDesign,
    *,
    if_match: str | None,
    force: bool,
) -> LibraryDesign:
    stored = load_library_design(project_id, create_if_missing=True)
    incoming.project_id = project_id
    try:
        return apply_design_version_for_save(stored, incoming, if_match=if_match, force=force)
    except ValueError:
        _raise_design_version_conflict(stored, if_match=if_match, incoming=incoming)
    return incoming


@router.get("/blocks")
async def get_blocks(
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    return {"blocks": BLOCK_METADATA}


@router.get("/pipeline/field-schema")
async def get_pipeline_field_schema(
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    from local_rag.design.pipeline_field_schema import list_pipeline_field_schema

    return list_pipeline_field_schema()


@router.get("/blocks/{block_type}/schema", responses=RESPONSE_404)
async def get_block_type_schema(
    block_type: str,
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    from local_rag.design.pipeline_field_schema import fields_for_block

    fields = fields_for_block(block_type)
    if not fields:
        raise HTTPException(status_code=404, detail=f"No schema for block type: {block_type}")
    return {"block_type": block_type, "fields": fields}


@router.get("/templates")
async def get_templates(
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    from local_rag.design.templates import list_templates
    return {"templates": list_templates()}


@router.post("/templates/{template_id}/apply", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def apply_template(
    template_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    from local_rag.design.templates import get_template
    from local_rag.design.loader import save_platform_design
    from local_rag.design.schema import PlatformDesign

    tpl = get_template(template_id)
    if tpl is None:
        raise HTTPException(status_code=404, detail="Template not found")
    design = PlatformDesign.from_dict(tpl["platform_design"])
    save_platform_design(design)
    return compile_all(design)


@router.get("/platform/design")
async def get_platform_design(
    response: Response,
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    oid = (org_id or "").strip()
    if oid:
        require_org_reader(oid)
    else:
        require_platform_admin()
    design = load_platform_design(org_id=org_id)
    response.headers["ETag"] = format_design_etag(design.design_version)
    issues = validate_platform_design(design)
    return {
        "design": design.to_dict(),
        "design_version": design.design_version,
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }


@router.put("/platform/design", responses=merge_responses(RESPONSE_403, RESPONSE_409, RESPONSE_422))
async def put_platform_design(
    body: PlatformDesignBody,
    compile_after: Annotated[bool, Query(alias="compile")] = True,
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
    force: Annotated[bool, Query(description="Overwrite server design without version check")] = False,
) -> dict[str, Any]:
    _require_platform_design_writer(org_id)
    incoming = PlatformDesign.from_dict(body.design)
    design = _prepare_platform_design_save(org_id, incoming, if_match=if_match, force=force)
    issues = validate_platform_design(design)
    if any(i.severity == "block" for i in issues):
        save_platform_design(design, org_id=org_id)
        raise HTTPException(
            status_code=422,
            detail={
                "code": ErrorCode.VALIDATION_ERROR.value,
                "detail": "Platform design has blocking validation issues.",
                "issues": _issues_payload(issues),
                "saved": True,
                "applied": False,
                "status": "blocked",
                "design_version": design.design_version,
            },
        )
    try:
        if compile_after:
            result = save_platform_settings(design, org_id=org_id)
            result["design_version"] = design.design_version
            return result
        save_platform_design(design, org_id=org_id)
        return {
            "saved": True,
            "applied": False,
            "issues": _issues_payload(issues),
            "post_save_hint": "ready",
            "design_version": design.design_version,
        }
    except ValueError as exc:
        log.warning("Platform design save failed validation: %s", exc)
        raise HTTPException(
            status_code=422,
            detail=problem_detail(code=ErrorCode.VALIDATION_ERROR, detail=str(exc)),
        ) from exc
    except Exception as exc:
        log.error("Platform design save failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=422,
            detail=problem_detail(
                code=ErrorCode.REQUEST_INVALID,
                detail="Platform design could not be compiled. Check model and structure settings.",
            ),
        ) from exc


@router.post("/platform/design/reset", responses=merge_responses(RESPONSE_403, RESPONSE_422))
async def post_reset_platform_design(
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    _require_platform_design_writer(org_id)
    try:
        return reset_platform_settings(org_id=org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=problem_detail(code=ErrorCode.VALIDATION_ERROR, detail=str(exc)),
        ) from exc


@router.post("/platform/design/compile", responses=merge_responses(RESPONSE_403, RESPONSE_422))
async def post_compile_platform(
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    _require_platform_design_writer(org_id)
    design = load_platform_design(org_id=org_id)
    issues = validate_platform_design(design)
    if any(i.severity == "block" for i in issues):
        return {
            "issues": _issues_payload(issues),
            "status": "blocked",
        }
    try:
        return compile_all(design, org_id=org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=problem_detail(code=ErrorCode.VALIDATION_ERROR, detail=str(exc)),
        ) from exc


@router.get(
    "/orgs/{org_id}/inference-secrets",
    responses=RESPONSE_403,
    deprecated=True,
)
async def get_org_inference_secrets(
    org_id: Annotated[str, Depends(_require_path_org_admin)],
) -> dict[str, bool]:
    raise HTTPException(
        status_code=410,
        detail=problem_detail(
            code=ErrorCode.VALIDATION_ERROR,
            detail=(
                "Inference secrets API removed. Connect cloud models via "
                "POST /api/organizations/{org_id}/models/connect "
                "(Platform → Organization defaults → Cloud inference models)."
            ),
        ),
    )


@router.put(
    "/orgs/{org_id}/inference-secrets",
    responses=RESPONSE_403,
    deprecated=True,
)
async def put_org_inference_secrets(
    org_id: Annotated[str, Depends(_require_path_org_admin)],
    body: OrgInferenceSecretsBody,
) -> dict[str, bool]:
    raise HTTPException(
        status_code=410,
        detail=problem_detail(
            code=ErrorCode.VALIDATION_ERROR,
            detail=(
                "Inference secrets API removed. Connect cloud models via "
                "POST /api/organizations/{org_id}/models/connect "
                "(Platform → Organization defaults → Cloud inference models)."
            ),
        ),
    )


def _platform_for_library(project_id: str) -> Any:
    from local_rag.org.storage import resolve_project_org_context
    oid, _ = resolve_project_org_context(project_id)
    return load_platform_design(org_id=oid)


@router.get("/libraries/{project_id}/design")
async def get_library_design(
    response: Response,
    project_id: Annotated[str, Depends(require_project_member_in_org)],
) -> dict[str, Any]:
    design = load_library_design(project_id, create_if_missing=True)
    platform = _platform_for_library(project_id)
    response.headers["ETag"] = format_design_etag(design.design_version)
    issues = validate_library_design(design, platform)
    return {
        "design": design.to_dict(),
        "design_version": design.design_version,
        "execution_order": execution_order_payload(design),
        **generation_status_payload(design),
        "active": resolved_models_payload(design, platform),
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }


@router.put("/libraries/{project_id}/design", responses=merge_responses(RESPONSE_409))
async def put_library_design(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
    body: LibraryDesignBody,
    compile_after: Annotated[bool, Query(alias="compile")] = True,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
    force: Annotated[bool, Query(description="Overwrite server design without version check")] = False,
) -> dict[str, Any]:
    incoming = LibraryDesign.from_dict(body.design)
    design = _prepare_library_design_save(
        project_id,
        incoming,
        if_match=if_match,
        force=force,
    )
    if not compile_after:
        platform = _platform_for_library(project_id)
        issues = validate_library_design(design, platform)
        save_library_design(design)
        return {
            "saved": True,
            "applied": False,
            "project_id": project_id,
            "active": resolved_models_payload(design, platform),
            "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
            "post_save_hint": "ready",
            "design_version": design.design_version,
        }
    result = save_library_settings(project_id, design)
    result["design_version"] = design.design_version
    return result


@router.post("/libraries/{project_id}/design/reset", responses=RESPONSE_404)
async def post_reset_library_design(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
) -> dict[str, Any]:
    return reset_library_settings(project_id)


@router.get("/libraries/{project_id}/design/history")
async def get_library_design_history(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
) -> dict[str, Any]:
    from local_rag.design.snapshots import list_library_design_snapshots
    return {
        "project_id": project_id,
        "snapshots": list_library_design_snapshots(project_id),
    }


@router.post("/libraries/{project_id}/design/snapshot")
async def post_library_design_snapshot(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
    body: DesignSnapshotBody,
) -> dict[str, Any]:
    from local_rag.design.snapshots import create_library_design_snapshot
    design = load_library_design(project_id, create_if_missing=True)
    meta = create_library_design_snapshot(
        project_id,
        design.to_dict(),
        name=body.name,
        design_version=design.design_version,
    )
    return {"project_id": project_id, **meta}


@router.get("/libraries/{project_id}/design/history/{snapshot_id}", responses=RESPONSE_404)
async def get_library_design_history_snapshot(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    snapshot_id: str,
) -> dict[str, Any]:
    from local_rag.design.snapshots import get_library_design_snapshot
    record = get_library_design_snapshot(project_id, snapshot_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Snapshot not found.")
    return {
        "project_id": project_id,
        "snapshot_id": record.get("snapshot_id") or snapshot_id,
        "name": record.get("name"),
        "created_at": record.get("created_at"),
        "design_version": record.get("design_version"),
        "design": record.get("design"),
    }


@router.post("/libraries/{project_id}/design/compile")
async def post_compile_library_design(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
) -> dict[str, Any]:
    design = load_library_design(project_id, create_if_missing=True)
    platform = _platform_for_library(project_id)
    from local_rag.org.storage import resolve_project_org_context
    oid, _ = resolve_project_org_context(project_id)
    manifest, issues = compile_library(design, platform=platform, org_id=oid)
    return {
        "project_id": manifest.project_id,
        "issues": [
            {"code": i.code, "severity": i.severity, "message": i.message}
            for i in issues
        ],
    }


@router.post("/libraries/{project_id}/apply", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def post_apply_library(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found. Save and compile first.")
    issues = apply_project(manifest, sync_process_runtime=True)
    blocking = [i for i in issues if i.severity == "block"]
    if blocking:
        raise HTTPException(
            status_code=400,
            detail=json.dumps(
                {
                    "status": resolve_user_status(issues),
                    "issues": [i.__dict__ for i in blocking],
                }
            ),
        )
    return {
        "applied": True,
        "project_id": project_id,
        "status": resolve_user_status(issues),
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }


@router.get("/libraries/{project_id}/prompts")
async def get_library_prompts(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    prompts = {}
    if manifest is not None:
        prompts = dict((manifest.generation or {}).get("prompts") or {})
    file_system = load_prompt_file(project_id, PROMPT_ANSWER_SYSTEM_FILE)
    file_user = load_prompt_file(project_id, PROMPT_USER_TEMPLATE_FILE)
    mcp_instructions = ""
    behavior_profile_id = ""
    if manifest is not None:
        generation = manifest.generation or {}
        mcp_instructions = str(generation.get("mcp_instructions", "") or "")
        behavior_profile_id = str(generation.get("behavior_profile_id", "") or "").strip()
    if not behavior_profile_id:
        behavior_profile_id = _behavior_profile_id_for_library(project_id, manifest)
    return {
        "prompts": {
            "answer_system": file_system or prompts.get("answer_system", ""),
            "user_template": file_user or prompts.get(
                "user_template", "{{context}}\n\nQuestion: {{question}}"
            ),
            "mcp_instructions": mcp_instructions,
            "behavior_profile_id": behavior_profile_id,
            "has_prompt_override_files": bool(file_system or file_user),
        },
    }


def _apply_prompt_body_to_design(project_id: str, body: PromptsBody) -> None:
    design = load_library_design(project_id, create_if_missing=False)
    if design is None:
        return
    blocks = dict(design.blocks or {})
    generator = dict(blocks.get("generator") or {})
    generator["mcp_instructions"] = body.mcp_instructions
    if body.behavior_profile_id is not None:
        generator["behavior_profile_id"] = body.behavior_profile_id.strip()
    if body.clear_prompt_overrides:
        generator["prompts"] = {}
    else:
        prompts = dict(generator.get("prompts") or {})
        prompts["answer_system"] = body.answer_system
        prompts["user_template"] = body.user_template
        generator["prompts"] = prompts
    blocks["generator"] = generator
    design.blocks = blocks
    save_library_design(design)


def _apply_prompt_body_to_manifest(project_id: str, body: PromptsBody) -> None:
    manifest = load_manifest(project_id)
    if manifest is None:
        return
    gen = dict(manifest.generation or {})
    if body.clear_prompt_overrides:
        gen["prompts"] = {}
    else:
        gen["prompts"] = {
            "answer_system": body.answer_system,
            "user_template": body.user_template,
            "answer_system_file": PROMPT_ANSWER_SYSTEM_FILE,
            "user_template_file": PROMPT_USER_TEMPLATE_FILE,
        }
    gen["mcp_instructions"] = body.mcp_instructions
    if body.behavior_profile_id is not None:
        gen["behavior_profile_id"] = body.behavior_profile_id.strip()
    manifest.generation = gen
    from local_rag.project.loader import save_manifest

    save_manifest(manifest)
    apply_project(manifest, sync_process_runtime=True)
    _invalidate_library_prompt_cache(project_id)


@router.put("/libraries/{project_id}/prompts")
async def put_library_prompts(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
    body: PromptsBody,
) -> dict[str, Any]:
    if body.clear_prompt_overrides:
        _clear_project_prompt_override_files(project_id)
    elif body.answer_system or body.user_template:
        save_prompt_file(project_id, PROMPT_ANSWER_SYSTEM_FILE, body.answer_system)
        save_prompt_file(project_id, PROMPT_USER_TEMPLATE_FILE, body.user_template)
    _apply_prompt_body_to_design(project_id, body)
    _apply_prompt_body_to_manifest(project_id, body)
    return {"saved": True}


@router.post("/libraries/{project_id}/prompt-templates/{template_id}/assign", responses=RESPONSE_404)
async def assign_library_prompt_template(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
    template_id: str,
) -> dict[str, Any]:
    from local_rag.org.storage import require_project_org_id
    from local_rag.prompt.config_cache import invalidate_prompt_config_cache

    try:
        org_id = require_project_org_id(project_id)
    except Exception:
        org_id = None
    template = get_template_registry().get(template_id, org_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    design = load_library_design(project_id, create_if_missing=True)
    blocks = dict(design.blocks or {})
    generator = dict(blocks.get("generator") or {})
    prompts = dict(generator.get("prompts") or {})
    prompts["answer_system"] = template.answer_system
    prompts["user_template"] = template.user_template
    generator["template_id"] = template.id
    if template.mcp_instructions:
        generator["mcp_instructions"] = template.mcp_instructions
    generator["prompts"] = prompts
    blocks["generator"] = generator
    design.blocks = blocks
    save_library_design(design)
    save_prompt_file(project_id, PROMPT_ANSWER_SYSTEM_FILE, template.answer_system)
    save_prompt_file(project_id, PROMPT_USER_TEMPLATE_FILE, template.user_template)
    manifest = load_manifest(project_id)
    if manifest is not None:
        gen = dict(manifest.generation or {})
        gen["template_id"] = template.id
        gen["prompts"] = {
            **dict(gen.get("prompts") or {}),
            "answer_system": template.answer_system,
            "user_template": template.user_template,
            "answer_system_file": PROMPT_ANSWER_SYSTEM_FILE,
            "user_template_file": PROMPT_USER_TEMPLATE_FILE,
        }
        if template.mcp_instructions:
            gen["mcp_instructions"] = template.mcp_instructions
        manifest.generation = gen
        from local_rag.project.loader import save_manifest

        save_manifest(manifest)
        apply_project(manifest, sync_process_runtime=True)
        invalidate_prompt_config_cache(org_id=org_id, project_id=project_id)
    return {
        "assigned": True,
        "project_id": project_id,
        "template_id": template.id,
        "template_label": template.label,
        "answer_system": template.answer_system,
        "user_template": template.user_template,
        "mcp_instructions": template.mcp_instructions,
    }


@router.post(
    "/libraries/{project_id}/behavior-profiles/{profile_id}/assign",
    responses=RESPONSE_404,
)
async def assign_library_behavior_profile(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
    profile_id: str,
) -> dict[str, Any]:
    from local_rag.org.storage import require_project_org_id
    from local_rag.prompt.config_cache import invalidate_prompt_config_cache

    try:
        org_id = require_project_org_id(project_id)
    except Exception:
        org_id = None
    template = get_template_registry().get(profile_id, org_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Behavior profile not found")
    design = load_library_design(project_id, create_if_missing=True)
    blocks = dict(design.blocks or {})
    generator = dict(blocks.get("generator") or {})
    generator["behavior_profile_id"] = template.id
    blocks["generator"] = generator
    design.blocks = blocks
    save_library_design(design)
    manifest = load_manifest(project_id)
    if manifest is not None:
        gen = dict(manifest.generation or {})
        gen["behavior_profile_id"] = template.id
        manifest.generation = gen
        from local_rag.project.loader import save_manifest

        save_manifest(manifest)
        apply_project(manifest, sync_process_runtime=True)
        invalidate_prompt_config_cache(org_id=org_id, project_id=project_id)
    return {
        "assigned": True,
        "project_id": project_id,
        "behavior_profile_id": template.id,
        "profile_label": template.label,
        "reference_only": True,
    }


@router.post("/libraries/{project_id}/prompts/clear-overrides")
async def clear_library_prompt_overrides(
    project_id: Annotated[str, Depends(require_project_member_in_org)],
) -> dict[str, Any]:
    _clear_project_prompt_override_files(project_id)
    design = load_library_design(project_id, create_if_missing=False)
    if design is not None:
        blocks = dict(design.blocks or {})
        generator = dict(blocks.get("generator") or {})
        generator["prompts"] = {}
        blocks["generator"] = generator
        design.blocks = blocks
        save_library_design(design)
    manifest = load_manifest(project_id)
    if manifest is not None:
        gen = dict(manifest.generation or {})
        gen["prompts"] = {}
        manifest.generation = gen
        from local_rag.project.loader import save_manifest

        save_manifest(manifest)
        apply_project(manifest, sync_process_runtime=True)
        _invalidate_library_prompt_cache(project_id)
    return {"cleared": True, "project_id": project_id}


@router.post("/libraries/{project_id}/generate-preview", responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_502, RESPONSE_503))
async def post_generate_preview(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    body: GeneratePreviewBody,
) -> dict[str, Any]:
    import time

    from local_rag import vectorstore
    from local_rag.generation.pipeline import GenerationPipeline

    if not vectorstore.is_ready():
        raise HTTPException(
            status_code=503,
            detail="Knowledge base not ready. Ingest documents first.",
        )
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project manifest not found.")
    t0 = time.perf_counter()
    pipeline = GenerationPipeline(manifest.to_dict())
    try:
        result = await pipeline.retrieve_and_generate(
            question=body.question,
            max_results=body.max_results,
        )
    except ValueError as exc:
        log.warning("Generate preview failed project=%s: %s", project_id, exc)
        raise_from_exception(exc, status_code=400)
    except Exception as exc:
        log.error("Generate preview error project=%s: %s", project_id, exc)
        raise_from_exception(exc, status_code=502)
    outcome = result.outcome
    chunks = [
        {
            "source": r.source,
            "page": r.page,
            "rerank_score": r.rerank_score,
            "document": r.document[:400],
        }
        for r in outcome.results
    ]
    return {
        "question": body.question,
        "answer": result.answer,
        "status": outcome.status,
        "chunks": chunks,
        "latency_ms": {
            "retrieval": outcome.metadata.total_ms,
            "generation": result.generation_ms,
            "total": (time.perf_counter() - t0) * 1000,
        },
    }


@router.get("/models", responses=merge_responses(RESPONSE_400, RESPONSE_502))
async def get_models(
    role: Annotated[str | None, Query()] = None,
    source: Annotated[str, Query()] = "offline",
    credential_id: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    if source == "provider":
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


@router.get("/credentials")
async def get_credentials() -> dict[str, Any]:
    return {"credentials": list_credentials()}


@router.post("/credentials", responses=RESPONSE_403)
async def post_credential(
    body: CredentialBody,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    meta = upsert_credential(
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
    if not delete_credential(credential_id):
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
