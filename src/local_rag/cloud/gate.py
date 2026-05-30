"""
LLM provider validation.

Cloud retrieval providers (TIR, Gemini embed/rerank, Jina) have been removed.
The retrieval stack is always local (model-server or on-device).

LLM generation is optional and provider-agnostic:
  - Empty          → search-only mode (no answer generation)
  - openai         → OpenAI or any OpenAI-compatible endpoint (BYOK)
  - anthropic      → Anthropic Claude (BYOK)
  - groq           → Groq (BYOK)
  - gemini         → Google Gemini (BYOK)
  - ollama         → local Ollama instance
"""

from __future__ import annotations

from urllib.parse import urlparse

KNOWN_LLM_PROVIDERS: frozenset[str] = frozenset(
    {"openai", "anthropic", "groq", "gemini", "ollama"}
)


class InferenceStackError(RuntimeError):
    """Raised when an unsupported or misconfigured LLM provider is requested."""


def _is_local_llm_base_url(base_url: str) -> bool:
    raw = str(base_url or "").strip()
    if not raw:
        return False
    try:
        host = (urlparse(raw).hostname or "").lower()
    except ValueError:
        return False
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local")


def assert_llm_provider_allowed(provider: str | None, base_url: str | None = None) -> None:
    """
    Validate that LLM_PROVIDER is a known provider, or empty (search-only).
    Custom base URLs pointing at private hosts are allowed with any provider name.
    """
    normalized = str(provider or "").strip().lower()
    if not normalized:
        return
    if normalized in KNOWN_LLM_PROVIDERS:
        return
    if _is_local_llm_base_url(base_url or ""):
        return
    raise InferenceStackError(
        f"Unknown LLM provider '{normalized}'. "
        f"Supported: {', '.join(sorted(KNOWN_LLM_PROVIDERS))} "
        f"— or leave LLM_PROVIDER empty for search-only mode."
    )


def validate_config_stack(merged: dict[str, str]) -> None:
    """Validate LLM provider in a config update payload."""
    llm_provider = str(merged.get("LLM_PROVIDER", "") or "").strip().lower()
    if llm_provider:
        assert_llm_provider_allowed(
            llm_provider,
            str(merged.get("LLM_BASE_URL", "") or ""),
        )


def cloud_provider_error(operation: str, cause: Exception | str) -> InferenceStackError:
    """Build a consistent error for a failed LLM provider call."""
    return InferenceStackError(f"{operation} failed: {cause}")
