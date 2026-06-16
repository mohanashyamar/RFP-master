"""Org and project prompt configuration resolution."""

from local_rag.prompt.defaults import (
    DEFAULT_USER_TEMPLATE,
    platform_default_answer_system,
)
from local_rag.prompt.types import (
    CollectionPromptConfig,
    PromptConfig,
    ResolvedPromptBundle,
    first_nonempty,
)

__all__ = [
    "CollectionPromptConfig",
    "DEFAULT_USER_TEMPLATE",
    "PromptConfig",
    "ResolvedPromptBundle",
    "first_nonempty",
    "platform_default_answer_system",
    "resolve_prompt_config",
    "resolve_prompt_config_uncached",
]


def resolve_prompt_config(*args, **kwargs):
    from local_rag.prompt.config import resolve_prompt_config as _resolve

    return _resolve(*args, **kwargs)


def resolve_prompt_config_uncached(*args, **kwargs):
    from local_rag.prompt.resolve import resolve_prompt_config_uncached as _resolve

    return _resolve(*args, **kwargs)
