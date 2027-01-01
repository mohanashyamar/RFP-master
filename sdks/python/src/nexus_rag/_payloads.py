"""Request payload builders shared by sync and async clients."""

from __future__ import annotations

from pathlib import Path
from typing import Any, BinaryIO

from nexus_rag.models import GenerateRequest, OrgQueryRequest, RetrievalFilters, SearchRequest, StartIngestRequest


def filters_payload(filters: RetrievalFilters | dict[str, Any] | None) -> dict[str, Any]:
    if filters is None:
        return {}
    if isinstance(filters, RetrievalFilters):
        return filters.to_payload()
    return {key: value for key, value in filters.items() if value is not None}


def search_payload(
    query: str,
    *,
    max_results: int = 5,
    query_variants: list[str] | None = None,
    filters: RetrievalFilters | dict[str, Any] | None = None,
) -> dict[str, Any]:
    body = SearchRequest(query=query, max_results=max_results, query_variants=query_variants or [])
    payload = body.model_dump(exclude_none=True)
    payload.update(filters_payload(filters))
    return payload


def generate_payload(
    question: str,
    *,
    max_results: int = 5,
    query_variants: list[str] | None = None,
    agentic: bool = False,
    agentic_max_steps: int = 3,
    filters: RetrievalFilters | dict[str, Any] | None = None,
) -> dict[str, Any]:
    body = GenerateRequest(
        question=question,
        max_results=max_results,
        query_variants=query_variants or [],
        agentic=agentic,
        agentic_max_steps=agentic_max_steps,
    )
    payload = body.model_dump(exclude_none=True)
    payload.update(filters_payload(filters))
    return payload


def org_query_payload(
    query: str,
    *,
    question: str | None = None,
    generate: bool = False,
    scope_node_id: str | None = None,
    max_results: int = 5,
    query_variants: list[str] | None = None,
    agentic: bool = False,
    agentic_max_steps: int = 3,
    filters: RetrievalFilters | dict[str, Any] | None = None,
) -> dict[str, Any]:
    body = OrgQueryRequest(
        query=query,
        question=question,
        generate=generate,
        scope_node_id=scope_node_id,
        max_results=max_results,
        query_variants=query_variants or [],
        agentic=agentic,
        agentic_max_steps=agentic_max_steps,
    )
    payload = body.model_dump(exclude_none=True)
    payload.update(filters_payload(filters))
    return payload


def start_ingest_payload(
    *,
    formats: list[str] | None = None,
    clean_first: bool = False,
    sweep_removed_sources: bool = True,
    run_after_utc: str | None = None,
    webhook_url: str | None = None,
    priority: str | None = "standard",
) -> dict[str, Any]:
    return StartIngestRequest(
        formats=formats,
        clean_first=clean_first,
        sweep_removed_sources=sweep_removed_sources,
        run_after_utc=run_after_utc,
        webhook_url=webhook_url,
        priority=priority,
    ).model_dump(exclude_none=True)


def upload_files(files: list[str | Path | tuple[str, BinaryIO | bytes]]) -> list[tuple[str, tuple[str, Any]]]:
    prepared: list[tuple[str, tuple[str, Any]]] = []
    for item in files:
        if isinstance(item, tuple):
            name, handle = item
            prepared.append(("files", (name, handle)))
            continue
        path = Path(item)
        prepared.append(("files", (path.name, path.read_bytes())))
    return prepared
