"""Generation settings loaded from project manifest."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.formatting.profiles import DEFAULT_CONTEXT_PROFILE, KNOWN_PROFILE_IDS
from local_rag.generation.template_registry import resolve_generation_prompts
from local_rag.prompt.defaults import DEFAULT_USER_TEMPLATE


def _resolve_max_output_tokens(raw: dict) -> int:
    from local_rag import config

    if raw.get("max_output_tokens") is not None:
        return int(raw["max_output_tokens"])
    return int(getattr(config, "LLM_MAX_OUTPUT_TOKENS", 4096) or 4096)


@dataclass
class GenerationConfig:
    enabled: bool = False
    credential_ref: str | None = None
    provider: str = ""
    model: str = ""
    temperature: float = 0.2
    max_output_tokens: int = 4096
    context_profile: str = DEFAULT_CONTEXT_PROFILE
    answer_system: str = ""
    user_template: str = DEFAULT_USER_TEMPLATE
    mcp_instructions: str = ""

    def effective_system_prompt(self) -> str:
        return self.answer_system.strip()


def generation_from_manifest(manifest: dict[str, Any] | None) -> GenerationConfig:
    raw = (manifest or {}).get("generation") or {}
    if not isinstance(raw, dict):
        return GenerationConfig()
    gen_block = dict(raw)
    answer_system, user_template = resolve_generation_prompts(gen_block)
    cfg = GenerationConfig(
        enabled=bool(raw.get("enabled", False)),
        credential_ref=str(raw["credential_ref"]).strip() if raw.get("credential_ref") else None,
        provider=str(raw.get("provider", "") or "").strip().lower(),
        model=str(raw.get("model", "") or "").strip(),
        temperature=float(raw.get("temperature", 0.2)),
        max_output_tokens=_resolve_max_output_tokens(raw),
        context_profile=str(
            raw.get("context_profile", DEFAULT_CONTEXT_PROFILE) or DEFAULT_CONTEXT_PROFILE
        ).strip().lower(),
        answer_system=answer_system,
        user_template=user_template,
        mcp_instructions=str(raw.get("mcp_instructions", "") or "").strip(),
    )
    for msg in validate_generation_config(cfg):
        from local_rag.logger import log
        log.warning("[generation] %s", msg)
    return cfg


def validate_generation_config(cfg: GenerationConfig) -> list[str]:
    """Return human-readable validation errors (empty if ok)."""
    errors: list[str] = []
    if not cfg.enabled:
        return errors
    if cfg.context_profile not in KNOWN_PROFILE_IDS:
        errors.append(f"Unknown context profile '{cfg.context_profile}'.")
    if not cfg.answer_system.strip():
        errors.append("Answer system prompt is required when generation is enabled.")
    if "{{question}}" not in cfg.user_template and "{{context}}" not in cfg.user_template:
        errors.append("User template should include {{question}} or {{context}}.")
    return errors
