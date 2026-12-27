"""Apply generation credential overrides for LLM calls."""

from __future__ import annotations

import contextvars
from contextlib import contextmanager
from typing import Iterator

from local_rag.design.credentials import get_credential_secret
from local_rag.generation.config import GenerationConfig
from local_rag.llm import llm_generation_context
from local_rag.logger import log

_llm_org_context: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "llm_org_context",
    default=None,
)


def get_generation_org_id() -> str | None:
    """Org scope for catalog LLM resolution (explicit context, else active org)."""
    explicit = (_llm_org_context.get() or "").strip()
    if explicit:
        return explicit
    try:
        from local_rag.org.context import get_active_org_id

        active = (get_active_org_id() or "").strip()
        return active or None
    except Exception:
        return None


@contextmanager
def generation_llm_env(cfg: GenerationConfig, *, org_id: str | None = None) -> Iterator[None]:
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
        else:
            log.warning("[generation] Credential ref resolved empty ref=%s", cfg.credential_ref)
    resolved_org = (org_id or "").strip() or None
    org_token = _llm_org_context.set(resolved_org)
    try:
        with llm_generation_context(
            provider=provider,
            api_key=api_key,
            model=model,
            base_url=base_url,
        ):
            yield
    finally:
        try:
            _llm_org_context.reset(org_token)
        except ValueError:
            _llm_org_context.set(None)
