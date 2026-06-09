"""Build ChromaDB ``where`` clauses for retrieval (kernel; API passes string filters)."""

from __future__ import annotations

from local_rag.index.filters import IndexFilter, build_index_filter
from local_rag.index.filters_chroma import translate_index_filter_to_chroma


def build_chroma_where(
    *,
    filter_source: str | None = None,
    filter_doc_type: str | None = None,
    filter_team: str | None = None,
    filter_doc_year: str | None = None,
    filter_corpus_type: str | None = None,
    filter_business_unit: str | None = None,
    filter_sheet_name: str | None = None,
    filter_chunk_kind: str | None = None,
    filter_group_label: str | None = None,
    filter_absent_in: str | None = None,
    filter_period: str | None = None,
    project_id: str | None = None,
    project_ids: list[str] | None = None,
    org_id: str | None = None,
) -> dict | None:
    """Combine metadata filters; returns None when unrestricted."""
    ast = build_index_filter(
        filter_source=filter_source,
        filter_doc_type=filter_doc_type,
        filter_team=filter_team,
        filter_doc_year=filter_doc_year,
        filter_corpus_type=filter_corpus_type,
        filter_business_unit=filter_business_unit,
        filter_sheet_name=filter_sheet_name,
        filter_chunk_kind=filter_chunk_kind,
        filter_group_label=filter_group_label,
        filter_absent_in=filter_absent_in,
        filter_period=filter_period,
        project_id=project_id,
        project_ids=project_ids,
        org_id=org_id,
    )
    return translate_index_filter_to_chroma(ast)


def index_filter_from_chroma_where(where: dict | None) -> IndexFilter:
    """Accept legacy Chroma where dicts as neutral filters."""
    if where is None:
        return None
    return dict(where)
