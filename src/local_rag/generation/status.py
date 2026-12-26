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


def no_llm_status_answer(status: str, message: str = "") -> str:
    """Return an accurate user-facing message when retrieval skips LLM generation."""
    clean_msg = (message or "").strip()
    if status == "retrieval_error":
        return clean_msg or "Retrieval failed due to a backend error. Please retry shortly."
    if status == "kb_not_ready":
        return clean_msg or "Knowledge base is not ready. Run indexing first."
    if status == "org_stopped":
        return clean_msg or "Organization is stopped. Start the organization before querying."
    if status == "scope_not_found":
        return clean_msg or "Requested scope was not found."
    return "Information not found in knowledge base."


def resolve_generation_api_status(retrieval_status: str, answer: str | None) -> str:
    """Return `generation_error` when the LLM failed but retrieval succeeded."""
    if is_generation_failure_answer(answer):
        return "generation_error"
    return retrieval_status
