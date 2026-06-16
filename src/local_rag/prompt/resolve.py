"""Uncached prompt resolution cascade."""

from __future__ import annotations

from typing import Any

from local_rag.prompt.defaults import DEFAULT_CONTEXT_PROFILE, DEFAULT_USER_TEMPLATE
from local_rag.prompt.resolve_layers import (
    apply_org_prompt_layer,
    apply_profile_prompt_layer,
    apply_project_prompt_layer,
    generation_block_for_project,
    initial_prompt_state,
)
from local_rag.prompt.types import CollectionPromptConfig, PromptConfig, ResolvedPromptBundle


def _collection_layer(org_id: str | None) -> tuple[CollectionPromptConfig, ...]:
    oid = (org_id or "").strip()
    if not oid:
        return ()
    from local_rag.db.org_collection_prompts_store import list_org_collection_prompts

    return tuple(list_org_collection_prompts(oid))


def resolve_prompt_config_uncached(
    *,
    org_id: str | None = None,
    project_id: str | None = None,
    manifest: dict[str, Any] | None = None,
) -> ResolvedPromptBundle:
    state = initial_prompt_state()
    apply_org_prompt_layer(state, org_id)
    gen_raw = generation_block_for_project(manifest, project_id)
    apply_profile_prompt_layer(state, gen_raw, org_id)
    apply_project_prompt_layer(state, gen_raw, org_id)
    prompts = PromptConfig(
        answer_system=state.answer_system,
        user_template=state.user_template or DEFAULT_USER_TEMPLATE,
        mcp_instructions=state.mcp_instructions,
        rerank_instruction=state.rerank_instruction,
        context_profile=state.context_profile or DEFAULT_CONTEXT_PROFILE,
        template_id=state.template_id,
        behavior_profile_id=state.behavior_profile_id,
    )
    return ResolvedPromptBundle(
        prompts=prompts,
        collection_prompts=_collection_layer(org_id),
        resolution_trace=state.trace,
    )
