"""Retrieval audit logging helpers for HTTP and MCP callers."""

from __future__ import annotations

from typing import Any

from local_rag.retrieval import RetrievalOutcome
from local_rag.retrieval_audit import log_retrieval_event


def audit_retrieval_outcome(
    *,
    tool: str,
    query: str,
    outcome: RetrievalOutcome,
    extra: dict[str, Any] | None = None,
) -> None:
    sources = [str(r.source) for r in outcome.results if getattr(r, "source", None)]
    log_retrieval_event(
        tool=tool,
        query=query,
        status=outcome.status,
        result_count=len(outcome.results),
        sources=sources,
        top_score=outcome.metadata.top_score if outcome.metadata is not None else None,
        extra=extra,
    )
