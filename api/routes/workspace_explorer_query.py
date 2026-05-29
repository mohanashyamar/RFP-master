"""FastAPI query dependencies for workspace document explorer routes."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Query

from local_rag.workspace.explorer import ExplorerFilters


@dataclass(frozen=True)
class ExplorerListQuery:
    scope_node_id: str
    page: int
    page_size: int
    sort_by: str
    sort_order: str
    filters: ExplorerFilters


@dataclass(frozen=True)
class ExplorerFacetsQuery:
    scope_node_id: str
    filters: ExplorerFilters


def explorer_list_query(
    scope_node_id: str = Query(..., description="Structure scope node to browse"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    sort_by: str = Query(default="source"),
    sort_order: str = Query(default="asc"),
    filter_source: str | None = Query(default=None),
    filter_source_query: str | None = Query(default=None),
    filter_doc_type: str | None = Query(default=None),
    filter_team: str | None = Query(default=None),
    filter_doc_year: str | None = Query(default=None),
    filter_corpus_type: str | None = Query(default=None),
    filter_business_unit: str | None = Query(default=None),
    filter_project_id: str | None = Query(default=None),
) -> ExplorerListQuery:
    return ExplorerListQuery(
        scope_node_id=scope_node_id,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
        filters=_explorer_filters(
            filter_source=filter_source,
            filter_source_query=filter_source_query,
            filter_doc_type=filter_doc_type,
            filter_team=filter_team,
            filter_doc_year=filter_doc_year,
            filter_corpus_type=filter_corpus_type,
            filter_business_unit=filter_business_unit,
            filter_project_id=filter_project_id,
        ),
    )


def explorer_facets_query(
    scope_node_id: str = Query(..., description="Structure scope node to browse"),
    filter_source: str | None = Query(default=None),
    filter_source_query: str | None = Query(default=None),
    filter_doc_type: str | None = Query(default=None),
    filter_team: str | None = Query(default=None),
    filter_doc_year: str | None = Query(default=None),
    filter_corpus_type: str | None = Query(default=None),
    filter_business_unit: str | None = Query(default=None),
    filter_project_id: str | None = Query(default=None),
) -> ExplorerFacetsQuery:
    return ExplorerFacetsQuery(
        scope_node_id=scope_node_id,
        filters=_explorer_filters(
            filter_source=filter_source,
            filter_source_query=filter_source_query,
            filter_doc_type=filter_doc_type,
            filter_team=filter_team,
            filter_doc_year=filter_doc_year,
            filter_corpus_type=filter_corpus_type,
            filter_business_unit=filter_business_unit,
            filter_project_id=filter_project_id,
        ),
    )


def _explorer_filters(
    *,
    filter_source: str | None,
    filter_source_query: str | None,
    filter_doc_type: str | None,
    filter_team: str | None,
    filter_doc_year: str | None,
    filter_corpus_type: str | None,
    filter_business_unit: str | None,
    filter_project_id: str | None,
) -> ExplorerFilters:
    return ExplorerFilters(
        filter_source=filter_source or "",
        filter_source_query=filter_source_query or "",
        filter_doc_type=filter_doc_type or "",
        filter_team=filter_team or "",
        filter_doc_year=filter_doc_year or "",
        filter_corpus_type=filter_corpus_type or "",
        filter_business_unit=filter_business_unit or "",
        filter_project_id=filter_project_id or "",
    )
