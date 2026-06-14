"""Map API request models to kernel index filters with org isolation enforced."""

from __future__ import annotations

from typing import Any, Protocol

from local_rag.index.filters import IndexFilter, build_index_filter


class IndexFilterRequest(Protocol):
    filter_source: str | None
    filter_doc_type: str | None
    filter_team: str | None
    filter_doc_year: str | None
    filter_corpus_type: str | None
    filter_business_unit: str | None
    filter_sheet_name: str | None
    filter_chunk_kind: str | None
    filter_group_label: str | None
    filter_absent_in: str | None
    filter_period: str | None
    filter_corpus_tags: dict[str, str] | None


def index_filter_from_request(
    req: IndexFilterRequest,
    *,
    org_id: str,
    project_scope: str | list[str] | None = None,
) -> IndexFilter:
    """Build backend-neutral index filter AST with mandatory org isolation."""
    return build_index_filter(
        filter_source=req.filter_source,
        filter_doc_type=req.filter_doc_type,
        filter_team=req.filter_team,
        filter_doc_year=req.filter_doc_year,
        filter_corpus_type=req.filter_corpus_type,
        filter_business_unit=req.filter_business_unit,
        filter_sheet_name=req.filter_sheet_name,
        filter_chunk_kind=req.filter_chunk_kind,
        filter_group_label=req.filter_group_label,
        filter_absent_in=req.filter_absent_in,
        filter_period=req.filter_period,
        filter_corpus_tags=req.filter_corpus_tags,
        org_id=org_id,
        project_scope=project_scope,
        require_org_id=True,
    )


def chroma_where_from_request(
    req: IndexFilterRequest,
    *,
    org_id: str,
    project_scope: str | list[str] | None = None,
) -> dict[str, Any] | None:
    """Legacy alias: Chroma where clause derived from neutral index filter."""
    from local_rag.index.filters_chroma import translate_index_filter_to_chroma

    return translate_index_filter_to_chroma(
        index_filter_from_request(req, org_id=org_id, project_scope=project_scope),
    )
