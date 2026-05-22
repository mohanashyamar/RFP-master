"""Apply generation credential overrides for LLM calls."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from local_rag.design.credentials import get_credential_secret
from local_rag.generation.config import GenerationConfig
from local_rag.llm import llm_generation_context


@contextmanager
def generation_llm_env(cfg: GenerationConfig) -> Iterator[None]:
    """Scope LLM routing to this generation config without mutating process env."""
    if not cfg.enabled:
        yield
        return
    provider = cfg.provider
    api_key = ""
    base_url = ""
    model = cfg.model
    if cfg.credential_ref:
        cred = get_credential_secret(cfg.credential_ref)
        if cred:
            provider = str(cred.get("provider", "") or cfg.provider)
            api_key = str(cred.get("api_key", ""))
            if cred.get("base_url"):
                base_url = str(cred["base_url"])
    with llm_generation_context(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
    ):
        yield
