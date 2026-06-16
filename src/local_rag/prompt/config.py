"""Resolve effective prompt configuration — public entry points."""

from __future__ import annotations

from typing import Any

from local_rag.prompt.config_cache import get_resolved_prompt_config
from local_rag.prompt.resolve import resolve_prompt_config_uncached
from local_rag.prompt.types import (
    CollectionPromptConfig,
    PromptConfig,
    ResolvedPromptBundle,
    first_nonempty,
)

__all__ = [
    "CollectionPromptConfig",
    "PromptConfig",
    "ResolvedPromptBundle",
    "first_nonempty",
    "resolve_prompt_config",
    "resolve_prompt_config_uncached",
]


def resolve_prompt_config(
    *,
    org_id: str | None = None,
    project_id: str | None = None,
    manifest: dict[str, Any] | None = None,
) -> ResolvedPromptBundle:
    return get_resolved_prompt_config(org_id=org_id, project_id=project_id, manifest=manifest)
