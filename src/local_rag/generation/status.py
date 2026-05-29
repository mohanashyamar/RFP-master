"""Map retrieval + LLM outcomes to API-facing generation status strings."""

from __future__ import annotations

GENERATION_FAILED_PREFIX = "Generation failed:"

RETRIEVAL_NO_LLM_STATUSES = frozenset({
    "empty_kb",
    "no_match",
    "retrieval_error",
    "kb_not_ready",
    "scope_not_found",
    "empty_scope",
    "org_stopped",
})


def is_generation_failure_answer(answer: str | None) -> bool:
    if not answer:
        return False
    return str(answer).startswith(GENERATION_FAILED_PREFIX)


def resolve_generation_api_status(retrieval_status: str, answer: str | None) -> str:
    """Return `generation_error` when the LLM failed but retrieval succeeded."""
    if is_generation_failure_answer(answer):
        return "generation_error"
    return retrieval_status
