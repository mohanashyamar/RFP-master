"""Layer helpers for uncached prompt resolution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from local_rag.generation.prompts import merge_prompts_from_files
from local_rag.generation.template_registry import get_template_registry, resolve_generation_prompts
from local_rag.prompt.defaults import (
    DEFAULT_CONTEXT_PROFILE,
    DEFAULT_USER_TEMPLATE,
    platform_default_answer_system,
    platform_mcp_instructions,
)
from local_rag.prompt.types import PromptConfig, first_nonempty


@dataclass
class PromptResolutionState:
    answer_system: str
    user_template: str
    mcp_instructions: str
    rerank_instruction: str
    context_profile: str
    template_id: str
    behavior_profile_id: str
    trace: dict[str, str] = field(default_factory=dict)


def initial_prompt_state() -> PromptResolutionState:
    return PromptResolutionState(
        answer_system=platform_default_answer_system(),
        user_template=DEFAULT_USER_TEMPLATE,
        mcp_instructions=platform_mcp_instructions(),
        rerank_instruction="",
        context_profile=DEFAULT_CONTEXT_PROFILE,
        template_id="",
        behavior_profile_id="",
        trace={
            "answer_system": "platform",
            "user_template": "platform",
            "mcp_instructions": "platform",
            "context_profile": "platform",
        },
    )


def _gen_text(gen_raw: dict[str, Any], key: str) -> str:
    return str(gen_raw.get(key, "") or "").strip()


def _apply_org_config_field(
    state: PromptResolutionState,
    row: Any,
    field_name: str,
    trace_key: str,
) -> None:
    value = getattr(row, field_name, None)
    if value:
        setattr(state, field_name, value)
        state.trace[trace_key] = "org"


def apply_org_prompt_layer(state: PromptResolutionState, org_id: str | None) -> None:
    oid = (org_id or "").strip()
    if not oid:
        return
    from local_rag.db.org_prompt_config_store import get_org_prompt_config

    row = get_org_prompt_config(oid)
    if row is None:
        return
    for field_name, trace_key in (
        ("answer_system", "answer_system"),
        ("user_template", "user_template"),
        ("mcp_instructions", "mcp_instructions"),
        ("rerank_instruction", "rerank_instruction"),
        ("context_profile", "context_profile"),
    ):
        _apply_org_config_field(state, row, field_name, trace_key)


def _profile_layer(profile_id: str, org_id: str | None) -> PromptConfig | None:
    pid = (profile_id or "").strip()
    if not pid:
        return None
    template = get_template_registry().get_for_org(pid, org_id)
    if template is None:
        return None
    return PromptConfig(
        answer_system=template.answer_system,
        user_template=template.user_template or DEFAULT_USER_TEMPLATE,
        mcp_instructions=template.mcp_instructions,
        template_id=template.id,
        behavior_profile_id=template.id,
    )


def _profile_prompt_flags(gen_raw: dict[str, Any]) -> tuple[bool, bool]:
    prompts_dict = gen_raw.get("prompts") if isinstance(gen_raw.get("prompts"), dict) else {}
    has_project_answer = bool(str(prompts_dict.get("answer_system", "") or "").strip())
    has_project_user = bool(str(prompts_dict.get("user_template", "") or "").strip())
    return has_project_answer, has_project_user


def _apply_profile_text_overrides(
    state: PromptResolutionState,
    profile_cfg: PromptConfig,
    *,
    has_project_answer: bool,
    has_project_user: bool,
) -> None:
    if profile_cfg.answer_system and not has_project_answer:
        state.answer_system = profile_cfg.answer_system
        state.trace["answer_system"] = "profile"
    if profile_cfg.user_template and not has_project_user:
        state.user_template = profile_cfg.user_template
        state.trace["user_template"] = "profile"


def _apply_profile_mcp_override(
    state: PromptResolutionState,
    gen_raw: dict[str, Any],
    profile_cfg: PromptConfig,
) -> None:
    if not profile_cfg.mcp_instructions:
        return
    project_mcp = _gen_text(gen_raw, "mcp_instructions")
    state.mcp_instructions = first_nonempty(
        project_mcp,
        profile_cfg.mcp_instructions,
        state.mcp_instructions,
    )
    if not project_mcp:
        state.trace["mcp_instructions"] = "profile"


def apply_profile_prompt_layer(
    state: PromptResolutionState,
    gen_raw: dict[str, Any],
    org_id: str | None,
) -> None:
    behavior_profile_id = str(gen_raw.get("behavior_profile_id", "") or "").strip()
    state.behavior_profile_id = behavior_profile_id
    profile_cfg = _profile_layer(behavior_profile_id, org_id)
    if profile_cfg is None:
        return
    has_project_answer, has_project_user = _profile_prompt_flags(gen_raw)
    _apply_profile_text_overrides(
        state,
        profile_cfg,
        has_project_answer=has_project_answer,
        has_project_user=has_project_user,
    )
    _apply_profile_mcp_override(state, gen_raw, profile_cfg)
    state.template_id = profile_cfg.template_id


def _apply_project_answer_layer(
    state: PromptResolutionState,
    prompts_dict: dict[str, Any],
    *,
    has_project_answer: bool,
    resolved_answer: str,
) -> None:
    if has_project_answer:
        state.answer_system = first_nonempty(
            str(prompts_dict.get("answer_system", "") or "").strip(),
            state.answer_system,
        )
        state.trace["answer_system"] = "project"
        return
    if not resolved_answer:
        return
    state.answer_system = first_nonempty(resolved_answer, state.answer_system)
    if resolved_answer != platform_default_answer_system():
        state.trace["answer_system"] = "project"


def _apply_project_user_layer(
    state: PromptResolutionState,
    prompts_dict: dict[str, Any],
    *,
    has_project_user: bool,
    resolved_user: str,
) -> None:
    if has_project_user:
        state.user_template = first_nonempty(
            str(prompts_dict.get("user_template", "") or "").strip(),
            state.user_template,
        )
        state.trace["user_template"] = "project"
        return
    if not resolved_user:
        return
    state.user_template = first_nonempty(resolved_user, state.user_template)


def _set_project_trace_field(
    state: PromptResolutionState,
    gen_raw: dict[str, Any],
    field_name: str,
    trace_key: str,
) -> None:
    value = _gen_text(gen_raw, field_name)
    if not value:
        return
    setattr(state, field_name, value)
    state.trace[trace_key] = "project"


def _apply_project_metadata_layer(
    state: PromptResolutionState,
    gen_raw: dict[str, Any],
) -> None:
    _set_project_trace_field(state, gen_raw, "mcp_instructions", "mcp_instructions")
    _set_project_trace_field(state, gen_raw, "context_profile", "context_profile")
    _set_project_trace_field(state, gen_raw, "rerank_instruction", "rerank_instruction")
    template_id = _gen_text(gen_raw, "template_id")
    if template_id:
        state.template_id = first_nonempty(template_id, state.template_id)


def apply_project_prompt_layer(
    state: PromptResolutionState,
    gen_raw: dict[str, Any],
    org_id: str | None,
) -> None:
    prompts_dict = gen_raw.get("prompts") if isinstance(gen_raw.get("prompts"), dict) else {}
    has_project_answer = bool(str(prompts_dict.get("answer_system", "") or "").strip())
    has_project_user = bool(str(prompts_dict.get("user_template", "") or "").strip())
    resolved_answer, resolved_user = resolve_generation_prompts(gen_raw, org_id=org_id)
    _apply_project_answer_layer(
        state,
        prompts_dict,
        has_project_answer=has_project_answer,
        resolved_answer=resolved_answer,
    )
    _apply_project_user_layer(
        state,
        prompts_dict,
        has_project_user=has_project_user,
        resolved_user=resolved_user,
    )
    _apply_project_metadata_layer(state, gen_raw)


def generation_block_for_project(
    manifest: dict[str, Any] | None,
    project_id: str | None,
) -> dict[str, Any]:
    raw_manifest = dict(manifest or {})
    pid = str(project_id or raw_manifest.get("project_id") or "").strip()
    gen_raw = dict(raw_manifest.get("generation") or {})
    if pid:
        gen_raw = merge_prompts_from_files(pid, gen_raw)
    return gen_raw
