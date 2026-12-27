"""Lightweight post-generation groundedness heuristics."""

from __future__ import annotations

import os
import re

from local_rag.logger import log

_WORD_RE = re.compile(r"[a-z0-9]{4,}|(?:[^\x00-\x7f\W_]|[\u0300-\u036f\u0591-\u05c7\u0610-\u065f\u0670\u0900-\u0d7f]){2,}", re.IGNORECASE | re.UNICODE)
_ABSTENTION_PHRASES = (
    "information not found in knowledge base",
    "not found in the knowledge base",
    "not found in knowledge base",
    "cannot be answered from the provided",
    "does not contain enough information",
    "no relevant information found",
    "not mentioned in the provided",
)


def _is_abstention_answer(answer: str) -> bool:
    low = (answer or "").strip().lower()
    if not low:
        return True
    return any(phrase in low for phrase in _ABSTENTION_PHRASES)


def _token_set(text: str) -> set[str]:
    return {token.lower() for token in _WORD_RE.findall(text or "")}


def groundedness_ratio(answer: str, context: str) -> float:
    """Share of answer tokens that also appear in retrieved context."""
    answer_tokens = _token_set(answer)
    if not answer_tokens:
        return 1.0
    context_tokens = _token_set(context)
    if not context_tokens:
        return 0.0
    overlap = answer_tokens & context_tokens
    return len(overlap) / len(answer_tokens)


def _grounding_check_enabled() -> bool:
    from local_rag.retrieval.adaptive_policy import grounding_check_active, parse_adaptive_mode_env

    legacy = os.getenv("GROUNDING_CHECK_ENABLED")
    explicit_mode = os.getenv("GROUNDING_CHECK_MODE", "").strip() or None
    try:
        from local_rag.runtime_config.access import active_rag_config

        cfg = active_rag_config()
        llm_configured = bool(
            (cfg.models.llm_provider or "").strip()
            or (cfg.models.llm_model or "").strip()
        )
        mode = parse_adaptive_mode_env(
            explicit_mode,
            legacy if not explicit_mode else None,
            default=cfg.models.grounding_check_mode,
        )
        return grounding_check_active(mode, llm_configured=llm_configured)
    except Exception as exc:
        log.warning("[generation] Grounding check error: %s", exc)
        mode = parse_adaptive_mode_env(explicit_mode, legacy, default="auto")
        llm_configured = bool(
            os.getenv("LLM_PROVIDER", "").strip() or os.getenv("LLM_MODEL", "").strip()
        )
        return grounding_check_active(mode, llm_configured=llm_configured)


def finalize_generated_answer(answer: str | None, context: str) -> str | None:
    """Sanitize a completed answer and apply the grounding check."""
    from local_rag.tool_output_sanitize import sanitize_generation_answer

    safe = sanitize_generation_answer(answer)
    if not safe:
        return safe
    grounded, _ = apply_grounding_check(safe, context)
    return grounded


def apply_grounding_check(answer: str, context: str) -> tuple[str, bool]:
    """Append a warning when the answer is weakly grounded in context."""
    if not _grounding_check_enabled():
        return answer, True
    if _is_abstention_answer(answer):
        return answer, True
    try:
        min_ratio = float(os.getenv("GROUNDING_MIN_RATIO", "0.12"))
    except ValueError:
        min_ratio = 0.12
    ratio = groundedness_ratio(answer, context)
    if ratio >= min_ratio:
        return answer, True
    note = "[Note: answer may not be fully grounded in retrieved context.]"
    if note in answer:
        return answer, False
    return f"{answer.rstrip()}\n\n{note}", False
