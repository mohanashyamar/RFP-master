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

from fastapi import APIRouter, Depends, HTTPException, Query

from api.errors import raise_from_exception
from pydantic import BaseModel, Field

from api.deps.org_scope import require_project_in_org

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
from local_rag.design.validator import validate_library_design, validate_platform_design
from local_rag.compatibility import resolve_user_status
from local_rag.generation.prompts import load_prompt_file, save_prompt_file
from local_rag.generation.template_registry import get_template_registry
from local_rag.project.loader import apply_project, load_manifest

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


class LibraryDesignBody(BaseModel):
    design: dict[str, Any]


class CredentialBody(BaseModel):
    label: str = Field(..., min_length=1)
    provider: str = Field(..., min_length=1)
    api_key: str = Field(..., min_length=1)
    base_url: str | None = None
    credential_id: str | None = None


class PromptsBody(BaseModel):
    answer_system: str = ""
    user_template: str = "{{context}}\n\nQuestion: {{question}}"


class GeneratePreviewBody(BaseModel):
    question: str = Field(..., min_length=1)
    max_results: int = Field(default=5, ge=1, le=20)


@router.get("/blocks")
async def get_blocks() -> dict[str, Any]:
    return {"blocks": BLOCK_METADATA}


@router.get("/templates")
async def get_templates() -> dict[str, Any]:
    from local_rag.design.templates import list_templates
    return {"templates": list_templates()}


@router.post("/templates/{template_id}/apply", responses=RESPONSE_404)
async def apply_template(template_id: str) -> dict[str, Any]:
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
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    design = load_platform_design(org_id=org_id)
    issues = validate_platform_design(design)
    return {
        "design": design.to_dict(),
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }


@router.put("/platform/design")
async def put_platform_design(
    body: PlatformDesignBody,
    compile_after: Annotated[bool, Query(alias="compile")] = True,
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    design = PlatformDesign.from_dict(body.design)
    if compile_after:
        return save_platform_settings(design, org_id=org_id)
    save_platform_design(design, org_id=org_id)
    issues = validate_platform_design(design)
    return {
        "saved": True,
        "applied": False,
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
        "post_save_hint": "ready",
    }


@router.post("/platform/design/reset")
async def post_reset_platform_design(
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    return reset_platform_settings(org_id=org_id)


@router.post("/platform/design/compile")
async def post_compile_platform(
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    design = load_platform_design(org_id=org_id)
    return compile_all(design, org_id=org_id)


def _platform_for_library(project_id: str) -> Any:
    from local_rag.org.storage import resolve_project_org_context
    oid, _ = resolve_project_org_context(project_id)
    return load_platform_design(org_id=oid)


@router.get("/libraries/{project_id}/design")
async def get_library_design(
    project_id: Annotated[str, Depends(require_project_in_org)],
) -> dict[str, Any]:
    design = load_library_design(project_id, create_if_missing=True)
    platform = _platform_for_library(project_id)
    issues = validate_library_design(design, platform)
    return {
        "design": design.to_dict(),
        "active": resolved_models_payload(design, platform),
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }


@router.put("/libraries/{project_id}/design")
async def put_library_design(
    project_id: Annotated[str, Depends(require_project_in_org)],
    body: LibraryDesignBody,
    compile_after: Annotated[bool, Query(alias="compile")] = True,
) -> dict[str, Any]:
    design = LibraryDesign.from_dict(body.design)
    if not compile_after:
        design.project_id = project_id
        save_library_design(design)
        platform = _platform_for_library(project_id)
        issues = validate_library_design(design, platform)
        return {
            "saved": True,
            "applied": False,
            "project_id": project_id,
            "active": resolved_models_payload(design, platform),
            "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
            "post_save_hint": "ready",
        }
    return save_library_settings(project_id, design)


@router.post("/libraries/{project_id}/design/reset", responses=RESPONSE_404)
async def post_reset_library_design(
    project_id: Annotated[str, Depends(require_project_in_org)],
) -> dict[str, Any]:
    return reset_library_settings(project_id)


@router.post("/libraries/{project_id}/design/compile")
async def post_compile_library_design(
    project_id: Annotated[str, Depends(require_project_in_org)],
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
    project_id: Annotated[str, Depends(require_project_in_org)],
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
    project_id: Annotated[str, Depends(require_project_in_org)],
) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    prompts = {}
    if manifest is not None:
        prompts = dict((manifest.generation or {}).get("prompts") or {})
    file_system = load_prompt_file(project_id, PROMPT_ANSWER_SYSTEM_FILE)
    file_user = load_prompt_file(project_id, PROMPT_USER_TEMPLATE_FILE)
    return {
        "prompts": {
            "answer_system": file_system or prompts.get("answer_system", ""),
            "user_template": file_user or prompts.get(
                "user_template", "{{context}}\n\nQuestion: {{question}}"
            ),
        },
    }


@router.put("/libraries/{project_id}/prompts")
async def put_library_prompts(
    project_id: Annotated[str, Depends(require_project_in_org)],
    body: PromptsBody,
) -> dict[str, Any]:
    save_prompt_file(project_id, PROMPT_ANSWER_SYSTEM_FILE, body.answer_system)
    save_prompt_file(project_id, PROMPT_USER_TEMPLATE_FILE, body.user_template)
    manifest = load_manifest(project_id)
    if manifest is not None:
        gen = dict(manifest.generation or {})
        gen["prompts"] = {
            "answer_system": body.answer_system,
            "user_template": body.user_template,
            "answer_system_file": PROMPT_ANSWER_SYSTEM_FILE,
            "user_template_file": PROMPT_USER_TEMPLATE_FILE,
        }
        manifest.generation = gen
        from local_rag.project.loader import save_manifest
        save_manifest(manifest)
        apply_project(manifest, sync_process_runtime=True)
    return {"saved": True}


@router.post("/libraries/{project_id}/prompt-templates/{template_id}/assign", responses=RESPONSE_404)
async def assign_library_prompt_template(
    project_id: Annotated[str, Depends(require_project_in_org)],
    template_id: str,
) -> dict[str, Any]:
    template = get_template_registry().get(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    design = load_library_design(project_id, create_if_missing=True)
    blocks = dict(design.blocks or {})
    generator = dict(blocks.get("generator") or {})
    prompts = dict(generator.get("prompts") or {})
    prompts["answer_system"] = template.answer_system
    prompts["user_template"] = template.user_template
    generator["template_id"] = template.id
    generator["prompts"] = prompts
    blocks["generator"] = generator
    design.blocks = blocks
    save_library_design(design)
    save_prompt_file(project_id, PROMPT_ANSWER_SYSTEM_FILE, template.answer_system)
    save_prompt_file(project_id, PROMPT_USER_TEMPLATE_FILE, template.user_template)
    manifest = load_manifest(project_id)
    if manifest is not None:
        apply_project(manifest, sync_process_runtime=True)
    return {
        "assigned": True,
        "project_id": project_id,
        "template_id": template.id,
        "template_label": template.label,
        "answer_system": template.answer_system,
        "user_template": template.user_template,
    }


@router.post("/libraries/{project_id}/generate-preview", responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_502, RESPONSE_503))
async def post_generate_preview(
    project_id: Annotated[str, Depends(require_project_in_org)],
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
        log.warning(f"Generate preview failed project={project_id}: {exc}")
        raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")
    except Exception as exc:
        log.error(f"Generate preview error project={project_id}: {exc}")
        raise_from_exception(exc, status_code=502, fallback_detail="Request could not be processed.")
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
            log.warning(f"List live models failed role={role} cred={credential_id}: {exc}")
            raise_from_exception(exc, status_code=502, fallback_detail="Request could not be processed.")
        return {"models": models, "source": "provider"}
    models = list_builder_models(role=role, source=source)
    return {"models": models, "source": "offline"}


@router.get("/credentials")
async def get_credentials() -> dict[str, Any]:
    return {"credentials": list_credentials()}


@router.post("/credentials")
async def post_credential(body: CredentialBody) -> dict[str, Any]:
    meta = upsert_credential(
        label=body.label,
        provider=body.provider,
        api_key=body.api_key,
        base_url=body.base_url,
        credential_id=body.credential_id,
    )
    return {"credential": meta}


@router.delete("/credentials/{credential_id}", responses=RESPONSE_404)
async def remove_credential(credential_id: str) -> dict[str, Any]:
    if not delete_credential(credential_id):
        raise HTTPException(status_code=404, detail="Credential not found.")
    return {"ok": True, "credential_id": credential_id}


@router.post("/credentials/{credential_id}/test", responses=RESPONSE_404)
async def test_credential(credential_id: str) -> dict[str, Any]:
    from local_rag.design.credentials import get_credential_secret
    from local_rag.design.providers_client import detect_provider, fetch_openai_compatible_models

    cred = get_credential_secret(credential_id)
    if cred is None:
        raise HTTPException(status_code=404, detail="Credential not found")
    base_url = cred.get("base_url") or "https://api.openai.com"
    try:
        models = await fetch_openai_compatible_models(base_url, str(cred.get("api_key", "")))
    except Exception as exc:
        return {"ok": False, "provider": detect_provider(base_url), "error": str(exc)}
    return {"ok": True, "provider": detect_provider(base_url), "model_count": len(models)}
