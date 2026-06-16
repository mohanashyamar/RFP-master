"""Shared prompt configuration types (no formatting imports)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def first_nonempty(*values: str) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


@dataclass(frozen=True)
class PromptConfig:
    answer_system: str = ""
    user_template: str = ""
    mcp_instructions: str = ""
    rerank_instruction: str = ""
    context_profile: str = ""
    template_id: str = ""
    behavior_profile_id: str = ""


@dataclass(frozen=True)
class CollectionPromptConfig:
    corpus_type: str
    label: str
    preamble: str = ""
    rerank_instruction: str = ""


@dataclass(frozen=True)
class ResolvedPromptBundle:
    prompts: PromptConfig
    collection_prompts: tuple[CollectionPromptConfig, ...] = ()
    resolution_trace: dict[str, str] = field(default_factory=dict)

    def to_cache_dict(self) -> dict[str, Any]:
        return {
            "prompts": {
                "answer_system": self.prompts.answer_system,
                "user_template": self.prompts.user_template,
                "mcp_instructions": self.prompts.mcp_instructions,
                "rerank_instruction": self.prompts.rerank_instruction,
                "context_profile": self.prompts.context_profile,
                "template_id": self.prompts.template_id,
                "behavior_profile_id": self.prompts.behavior_profile_id,
            },
            "collection_prompts": [
                {
                    "corpus_type": row.corpus_type,
                    "label": row.label,
                    "preamble": row.preamble,
                    "rerank_instruction": row.rerank_instruction,
                }
                for row in self.collection_prompts
            ],
            "resolution_trace": dict(self.resolution_trace),
        }

    @classmethod
    def from_cache_dict(cls, raw: dict[str, Any]) -> ResolvedPromptBundle:
        from local_rag.prompt.defaults import DEFAULT_CONTEXT_PROFILE, DEFAULT_USER_TEMPLATE

        prompts_raw = raw.get("prompts") if isinstance(raw.get("prompts"), dict) else {}
        rows = _collection_prompts_from_cache(raw)
        return cls(
            prompts=PromptConfig(
                answer_system=str(prompts_raw.get("answer_system", "") or ""),
                user_template=str(prompts_raw.get("user_template", "") or "") or DEFAULT_USER_TEMPLATE,
                mcp_instructions=str(prompts_raw.get("mcp_instructions", "") or ""),
                rerank_instruction=str(prompts_raw.get("rerank_instruction", "") or ""),
                context_profile=str(prompts_raw.get("context_profile", "") or "") or DEFAULT_CONTEXT_PROFILE,
                template_id=str(prompts_raw.get("template_id", "") or ""),
                behavior_profile_id=str(prompts_raw.get("behavior_profile_id", "") or ""),
            ),
            collection_prompts=tuple(rows),
            resolution_trace=dict(raw.get("resolution_trace") or {}),
        )


def _collection_prompts_from_cache(raw: dict[str, Any]) -> list[CollectionPromptConfig]:
    rows: list[CollectionPromptConfig] = []
    for item in raw.get("collection_prompts") or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            CollectionPromptConfig(
                corpus_type=str(item.get("corpus_type", "") or ""),
                label=str(item.get("label", "") or ""),
                preamble=str(item.get("preamble", "") or ""),
                rerank_instruction=str(item.get("rerank_instruction", "") or ""),
            )
        )
    return rows
