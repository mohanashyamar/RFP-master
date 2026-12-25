"""Builder library prompt routes: prompts, template/profile assignment, generate preview."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from api.deps.org_scope import require_project_admin_in_org, require_project_reader_in_org
from api.errors import raise_from_exception
from api.openapi_responses import RESPONSE_400, RESPONSE_404, RESPONSE_502, RESPONSE_503, merge_responses
from api.routes.builder_modules.compat import builder_call
from api.routes.builder_modules.shared import (
    PROMPT_ANSWER_SYSTEM_FILE,
    PROMPT_USER_TEMPLATE_FILE,
    GeneratePreviewBody,
    PromptsBody,
)
from local_rag.logger import log

router = APIRouter()

@router.get("/libraries/{project_id}/prompts")
async def get_library_prompts(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
) -> dict[str, Any]:
    manifest = builder_call("load_manifest", project_id)
    prompts = {}
    if manifest is not None:
        prompts = dict((manifest.generation or {}).get("prompts") or {})
    file_system = builder_call("load_prompt_file", project_id, PROMPT_ANSWER_SYSTEM_FILE)
    file_user = builder_call("load_prompt_file", project_id, PROMPT_USER_TEMPLATE_FILE)
    mcp_instructions = ""
    behavior_profile_id = ""
    if manifest is not None:
        generation = manifest.generation or {}
        mcp_instructions = str(generation.get("mcp_instructions", "") or "")
        behavior_profile_id = str(generation.get("behavior_profile_id", "") or "").strip()
    if not behavior_profile_id:
        behavior_profile_id = builder_call("_behavior_profile_id_for_library", project_id, manifest)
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
    design = builder_call("load_library_design", project_id, create_if_missing=False)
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
    builder_call("save_library_design", design)


def _apply_prompt_body_to_manifest(project_id: str, body: PromptsBody) -> None:
    manifest = builder_call("load_manifest", project_id)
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
    builder_call("apply_project", manifest, sync_process_runtime=True)
    builder_call("_invalidate_library_prompt_cache", project_id)


@router.put("/libraries/{project_id}/prompts")
async def put_library_prompts(
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
    body: PromptsBody,
) -> dict[str, Any]:
    if body.clear_prompt_overrides:
        builder_call("_clear_project_prompt_override_files", project_id)
    elif body.answer_system or body.user_template:
        builder_call("save_prompt_file", project_id, PROMPT_ANSWER_SYSTEM_FILE, body.answer_system)
        builder_call("save_prompt_file", project_id, PROMPT_USER_TEMPLATE_FILE, body.user_template)
    builder_call("_apply_prompt_body_to_design", project_id, body)
    builder_call("_apply_prompt_body_to_manifest", project_id, body)
    return {"saved": True}


@router.post("/libraries/{project_id}/prompt-templates/{template_id}/assign", responses=RESPONSE_404)
async def assign_library_prompt_template(
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
    template_id: str,
) -> dict[str, Any]:
    from local_rag.org.storage import require_project_org_id
    from local_rag.prompt.config_cache import invalidate_prompt_config_cache

    try:
        org_id = require_project_org_id(project_id)
    except Exception:
        org_id = None
    template = builder_call("get_template_registry").get(template_id, org_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    design = builder_call("load_library_design", project_id, create_if_missing=True)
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
    builder_call("save_library_design", design)
    builder_call("save_prompt_file", project_id, PROMPT_ANSWER_SYSTEM_FILE, template.answer_system)
    builder_call("save_prompt_file", project_id, PROMPT_USER_TEMPLATE_FILE, template.user_template)
    manifest = builder_call("load_manifest", project_id)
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
        builder_call("apply_project", manifest, sync_process_runtime=True)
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
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
    profile_id: str,
) -> dict[str, Any]:
    from local_rag.org.storage import require_project_org_id
    from local_rag.prompt.config_cache import invalidate_prompt_config_cache

    try:
        org_id = require_project_org_id(project_id)
    except Exception:
        org_id = None
    template = builder_call("get_template_registry").get(profile_id, org_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Behavior profile not found")
    design = builder_call("load_library_design", project_id, create_if_missing=True)
    blocks = dict(design.blocks or {})
    generator = dict(blocks.get("generator") or {})
    generator["behavior_profile_id"] = template.id
    blocks["generator"] = generator
    design.blocks = blocks
    builder_call("save_library_design", design)
    manifest = builder_call("load_manifest", project_id)
    if manifest is not None:
        gen = dict(manifest.generation or {})
        gen["behavior_profile_id"] = template.id
        manifest.generation = gen
        from local_rag.project.loader import save_manifest

        save_manifest(manifest)
        builder_call("apply_project", manifest, sync_process_runtime=True)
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
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
) -> dict[str, Any]:
    builder_call("_clear_project_prompt_override_files", project_id)
    design = builder_call("load_library_design", project_id, create_if_missing=False)
    if design is not None:
        blocks = dict(design.blocks or {})
        generator = dict(blocks.get("generator") or {})
        generator["prompts"] = {}
        blocks["generator"] = generator
        design.blocks = blocks
        builder_call("save_library_design", design)
    manifest = builder_call("load_manifest", project_id)
    if manifest is not None:
        gen = dict(manifest.generation or {})
        gen["prompts"] = {}
        manifest.generation = gen
        from local_rag.project.loader import save_manifest

        save_manifest(manifest)
        builder_call("apply_project", manifest, sync_process_runtime=True)
        builder_call("_invalidate_library_prompt_cache", project_id)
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
    manifest = builder_call("load_manifest", project_id)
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

