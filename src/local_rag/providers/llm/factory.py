"""Build LLMClient implementations from config and plugin registry."""

from __future__ import annotations

from local_rag.contracts.llm import LLMClient
from local_rag.plugins.registry import get_llm_provider_registry, register_llm_class
from local_rag.providers.llm.anthropic import AnthropicLLM
from local_rag.providers.llm.openai_compat import OpenAICompatLLM

_ALIASES: dict[str, str] = {
    "": "openai_compat",
    "local": "openai_compat",
    "openai": "openai_compat",
    "ollama": "openai_compat",
    "groq": "openai_compat",
    "gemini": "openai_compat",
}


def register_builtin_llm_providers() -> None:
    """Register built-in LLM provider classes (idempotent)."""
    register_llm_class("openai_compat", OpenAICompatLLM)
    register_llm_class("openai", OpenAICompatLLM)
    register_llm_class("ollama", OpenAICompatLLM)
    register_llm_class("anthropic", AnthropicLLM)


def build_llm_provider(provider_name: str | None = None) -> LLMClient:
    """Instantiate LLM client for ``provider_name`` or ``config.LLM_PROVIDER``."""
    from local_rag import config

    name = (provider_name or config.LLM_PROVIDER or "").strip().lower()
    canonical = _ALIASES.get(name, name)
    registry = get_llm_provider_registry()
    if not registry:
        register_builtin_llm_providers()
        registry = get_llm_provider_registry()
    cls = registry.get(canonical)
    if cls is None:
        if not name:
            return OpenAICompatLLM()
        valid = sorted(registry)
        raise ValueError(
            f"Unknown LLM provider: {name!r}. "
            f"Registered providers: {valid or ['openai_compat', 'anthropic']}"
        )
    return cls()
