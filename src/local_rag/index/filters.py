"""Backend-neutral index filter AST for retrieval scope."""

from __future__ import annotations

from typing import Any

from local_rag.ingest.corpus_tags import ALLOWED_CORPUS_TAG_KEYS

IndexFilter = dict[str, Any] | None


def _append_org_filter(conditions: list[dict[str, Any]], org_id: str | None) -> None:
    if org_id and str(org_id).strip():
        conditions.append({"org_id": {"$eq": str(org_id).strip()}})


def _append_project_filters(
    conditions: list[dict[str, Any]],
    *,
    project_id: str | None,
    project_ids: list[str] | None,
) -> None:
    if project_id:
        conditions.append({"project_id": {"$eq": project_id}})
        return
    if not project_ids:
        return
    ids = [pid for pid in project_ids if pid]
    if len(ids) == 1:
        conditions.append({"project_id": {"$eq": ids[0]}})
    elif len(ids) > 1:
        conditions.append({"project_id": {"$in": ids}})


def _append_tag_filters(conditions: list[dict[str, Any]], tag_filters: dict[str, str | None]) -> None:
    for key, value in tag_filters.items():
        if key not in ALLOWED_CORPUS_TAG_KEYS:
            continue
        if value and str(value).strip():
            conditions.append({key: {"$eq": str(value).strip()}})


def build_index_filter(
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
) -> IndexFilter:
    """Build a neutral metadata filter AST (Chroma-compatible shape)."""
    conditions: list[dict[str, Any]] = []
    _append_org_filter(conditions, org_id)
    _append_project_filters(conditions, project_id=project_id, project_ids=project_ids)
    if filter_source:
        conditions.append({"source": {"$eq": filter_source}})
    if filter_doc_type:
        conditions.append({"type": {"$eq": filter_doc_type.lower()}})
    if filter_sheet_name and str(filter_sheet_name).strip():
        conditions.append({"sheet_name": {"$eq": str(filter_sheet_name).strip()}})
    if filter_chunk_kind and str(filter_chunk_kind).strip():
        conditions.append({"chunk_kind": {"$eq": str(filter_chunk_kind).strip()}})
    if filter_group_label and str(filter_group_label).strip():
        conditions.append({"group_label": {"$eq": str(filter_group_label).strip()}})
    if filter_absent_in and str(filter_absent_in).strip():
        needle = str(filter_absent_in).strip()
        conditions.append({"absent_in": {"$contains": needle}})
    if filter_period and str(filter_period).strip():
        conditions.append({"period": {"$eq": str(filter_period).strip()}})
    _append_tag_filters(
        conditions,
        {
            "team": filter_team,
            "doc_year": filter_doc_year,
            "corpus_type": filter_corpus_type,
            "business_unit": filter_business_unit,
        },
    )
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}
