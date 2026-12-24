"""Business logic for org prompt configuration."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_collection_prompts_store import (
    delete_org_collection_prompt,
    get_org_collection_prompt,
    list_org_collection_prompts,
    upsert_org_collection_prompt,
)
from local_rag.db.org_prompt_config_store import delete_org_prompt_config, get_org_prompt_config, upsert_org_prompt_config
from local_rag.db.organization_store import ensure_organization
from local_rag.prompt.config_cache import invalidate_prompt_config_cache
from local_rag.prompt.defaults import DEFAULT_USER_TEMPLATE, platform_default_answer_system, platform_mcp_instructions
from local_rag.formatting.profiles import DEFAULT_CONTEXT_PROFILE


def _platform_defaults() -> dict[str, str]:
    return {
        "answer_system": platform_default_answer_system(),
        "user_template": DEFAULT_USER_TEMPLATE,
        "mcp_instructions": platform_mcp_instructions(),
        "rerank_instruction": "",
        "context_profile": DEFAULT_CONTEXT_PROFILE,
    }


def _effective_prompt_payload(org_id: str) -> dict[str, Any]:
    defaults = _platform_defaults()
    row = get_org_prompt_config(org_id)
    overrides = {}
    if row is not None:
        if row.answer_system:
            overrides["answer_system"] = row.answer_system
        if row.user_template:
            overrides["user_template"] = row.user_template
        if row.mcp_instructions:
            overrides["mcp_instructions"] = row.mcp_instructions
        if row.rerank_instruction:
            overrides["rerank_instruction"] = row.rerank_instruction
        if row.context_profile:
            overrides["context_profile"] = row.context_profile
    effective = {**defaults, **overrides}
    return {
        "org_id": org_id,
        "configured": row is not None and bool(overrides),
        "values": effective,
        "overrides": overrides,
        "platform_defaults": defaults,
    }


def get_org_prompt_config_payload(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return _effective_prompt_payload(org_id)


def patch_org_prompt_config(
    org_id: str,
    *,
    answer_system: str | None = None,
    user_template: str | None = None,
    mcp_instructions: str | None = None,
    rerank_instruction: str | None = None,
    context_profile: str | None = None,
    reset_to_platform_defaults: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    if reset_to_platform_defaults:
        delete_org_prompt_config(org_id)
        invalidate_prompt_config_cache(org_id=org_id)
        return get_org_prompt_config_payload(org_id)
    if rerank_instruction is not None and len(rerank_instruction) > 500:
        raise ValueError("Search focus must be under 500 characters.")
    upsert_org_prompt_config(
        org_id,
        answer_system=answer_system,
        user_template=user_template,
        mcp_instructions=mcp_instructions,
        rerank_instruction=rerank_instruction,
        context_profile=context_profile,
        merge=True,
    )
    invalidate_prompt_config_cache(org_id=org_id)
    return get_org_prompt_config_payload(org_id)


def delete_org_prompt(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_prompt_config(org_id)
    invalidate_prompt_config_cache(org_id=org_id)
    return get_org_prompt_config_payload(org_id)


def list_collection_prompts(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    rows = list_org_collection_prompts(org_id)
    return {
        "org_id": org_id,
        "items": [
            {
                "corpus_type": row.corpus_type,
                "label": row.label,
                "preamble": row.preamble,
                "rerank_instruction": row.rerank_instruction,
            }
            for row in rows
        ],
    }


def put_collection_prompt(
    org_id: str,
    *,
    corpus_type: str,
    label: str,
    preamble: str = "",
    rerank_instruction: str = "",
) -> dict[str, Any]:
    ensure_organization(org_id)
    if len(preamble) > 2000:
        raise ValueError("Reading instructions must be under 2,000 characters.")
    if len(rerank_instruction) > 500:
        raise ValueError("Search focus must be under 500 characters.")
    row = upsert_org_collection_prompt(
        org_id,
        corpus_type=corpus_type,
        label=label,
        preamble=preamble,
        rerank_instruction=rerank_instruction,
    )
    invalidate_prompt_config_cache(org_id=org_id)
    return {
        "corpus_type": row.corpus_type,
        "label": row.label,
        "preamble": row.preamble,
        "rerank_instruction": row.rerank_instruction,
    }


def delete_collection_prompt(org_id: str, corpus_type: str) -> bool:
    ensure_organization(org_id)
    deleted = delete_org_collection_prompt(org_id, corpus_type)
    if deleted:
        invalidate_prompt_config_cache(org_id=org_id)
    return deleted


def get_collection_prompt(org_id: str, corpus_type: str) -> dict[str, Any] | None:
    ensure_organization(org_id)
    row = get_org_collection_prompt(org_id, corpus_type)
    if row is None:
        return None
    return {
        "corpus_type": row.corpus_type,
        "label": row.label,
        "preamble": row.preamble,
        "rerank_instruction": row.rerank_instruction,
    }


def test_collection_prompt(
    org_id: str,
    corpus_type: str,
    *,
    question: str,
    project_id: str,
    max_results: int = 5,
) -> dict[str, Any]:
    from api.constants import DOCUMENT_TYPE_NOT_FOUND
    from local_rag import vectorstore
    from local_rag.formatting.xml_delimited import compile_xml_context
    from local_rag.project.loader import load_manifest
    from local_rag.retrieval import execute_retrieval_strict

    ensure_organization(org_id)
    row = get_org_collection_prompt(org_id, corpus_type)
    if row is None:
        raise ValueError(DOCUMENT_TYPE_NOT_FOUND)
    if not vectorstore.is_ready():
        raise ValueError("Knowledge base is not ready for this library.")
    manifest = load_manifest(project_id)
    if manifest is None:
        raise ValueError("Project manifest not found")
    from local_rag.org.storage import require_project_org_id

    if require_project_org_id(project_id) != org_id:
        raise ValueError("Project does not belong to this organization.")
    from local_rag.index.filters import build_index_filter

    where = build_index_filter(
        org_id=org_id,
        project_scope=project_id,
        require_org_id=True,
    )
    outcome = execute_retrieval_strict(
        query=question,
        max_results=max_results,
        where=where,
    )
    filtered = [
        res
        for res in outcome.results
        if str(getattr(res, "corpus_type", "") or "").strip() == corpus_type
    ]
    context = compile_xml_context(
        filtered or list(outcome.results),
        collection_configs=(row,),
    )
    return {
        "org_id": org_id,
        "corpus_type": corpus_type,
        "question": question,
        "project_id": project_id,
        "status": outcome.status,
        "result_count": len(filtered or outcome.results),
        "context_preview": context[:4000],
    }
