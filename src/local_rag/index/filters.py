"""Backend-neutral index filter AST for retrieval scope."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.ingest.corpus_tags import ALLOWED_CORPUS_TAG_KEYS, resolve_allowed_corpus_tag_keys
from local_rag.org.isolation import OrgIsolationError

IndexFilter = dict[str, Any] | None

ORG_ID_REQUIRED_MSG = "org_id is required for scoped retrieval filters."


@dataclass(frozen=True, slots=True)
class IndexFilterParams:
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None
    filter_sheet_name: str | None = None
    filter_chunk_kind: str | None = None
    filter_group_label: str | None = None
    filter_absent_in: str | None = None
    filter_period: str | None = None
    filter_corpus_tags: dict[str, str] | None = None
    project_scope: str | list[str] | None = None
    org_id: str | None = None
    require_org_id: bool = False


def _append_org_filter(conditions: list[dict[str, Any]], org_id: str | None) -> None:
    if org_id and str(org_id).strip():
        conditions.append({"org_id": {"$eq": str(org_id).strip()}})


def _collect_org_id_values(filters: Any, found: set[str], *, depth: int = 0) -> None:
    if depth > 16 or not isinstance(filters, dict):
        return
    org_predicate = filters.get("org_id")
    if isinstance(org_predicate, dict):
        if "$eq" in org_predicate:
            value = org_predicate.get("$eq")
            if value is not None and str(value).strip():
                found.add(str(value).strip())
        if "$in" in org_predicate and isinstance(org_predicate.get("$in"), list):
            for item in org_predicate["$in"]:
                if item is not None and str(item).strip():
                    found.add(str(item).strip())
    for op in ("$and", "$or"):
        clauses = filters.get(op)
        if isinstance(clauses, list):
            for item in clauses:
                _collect_org_id_values(item, found, depth=depth + 1)


def assert_filter_org_compatible(org_id: str, filters: IndexFilter) -> None:
    """Reject filter ASTs that reference a different tenant org_id."""
    if not filters or not isinstance(filters, dict):
        return
    expected = (org_id or "").strip()
    if not expected:
        return
    referenced: set[str] = set()
    _collect_org_id_values(filters, referenced)
    foreign = referenced - {expected}
    if foreign:
        raise OrgIsolationError(
            f"Filter references foreign org_id(s) {sorted(foreign)!r} outside active tenant {expected!r}."
        )


def org_id_from_index_filter(filters: IndexFilter) -> str | None:
    """Extract unambiguous org_id equality from a neutral filter AST, if present."""
    if not filters or not isinstance(filters, dict):
        return None
    org_ids: set[str] = set()
    _extract_and_org_ids(filters, org_ids)
    if len(org_ids) > 1:
        raise OrgIsolationError(f"Conflicting org_id predicates in filter: {sorted(org_ids)!r}")
    return next(iter(org_ids), None)


def _extract_and_org_ids(filters: dict[str, Any], out: set[str], *, depth: int = 0) -> None:
    if depth > 16:
        return
    org_predicate = filters.get("org_id")
    if isinstance(org_predicate, dict):
        value = org_predicate.get("$eq")
        if value is not None and str(value).strip():
            out.add(str(value).strip())
    for item in filters.get("$and") or []:
        if isinstance(item, dict):
            _extract_and_org_ids(item, out, depth=depth + 1)


def _append_project_filters(
    conditions: list[dict[str, Any]],
    *,
    project_scope: str | list[str] | None,
) -> None:
    if project_scope is None:
        return
    if isinstance(project_scope, str):
        if project_scope:
            conditions.append({"project_id": {"$eq": project_scope}})
        return
    ids = [pid for pid in project_scope if pid]
    if len(ids) == 1:
        conditions.append({"project_id": {"$eq": ids[0]}})
    elif len(ids) > 1:
        conditions.append({"project_id": {"$in": ids}})


def _append_tag_filters(
    conditions: list[dict[str, Any]],
    tag_filters: dict[str, str | None],
    *,
    allowed_keys: frozenset[str] | None = None,
) -> None:
    keys = allowed_keys or ALLOWED_CORPUS_TAG_KEYS
    for key, value in tag_filters.items():
        if key not in keys:
            continue
        if value and str(value).strip():
            conditions.append({key: {"$eq": str(value).strip()}})


def _append_metadata_filters(conditions: list[dict[str, Any]], params: IndexFilterParams) -> None:
    if params.filter_source:
        conditions.append({"source": {"$eq": params.filter_source}})
    if params.filter_doc_type:
        conditions.append({"type": {"$eq": params.filter_doc_type.lower()}})
    if params.filter_sheet_name and str(params.filter_sheet_name).strip():
        conditions.append({"sheet_name": {"$eq": str(params.filter_sheet_name).strip()}})
    if params.filter_chunk_kind and str(params.filter_chunk_kind).strip():
        conditions.append({"chunk_kind": {"$eq": str(params.filter_chunk_kind).strip()}})
    if params.filter_group_label and str(params.filter_group_label).strip():
        conditions.append({"group_label": {"$eq": str(params.filter_group_label).strip()}})
    if params.filter_absent_in and str(params.filter_absent_in).strip():
        needle = str(params.filter_absent_in).strip()
        conditions.append({"absent_in": {"$contains": needle}})
    if params.filter_period and str(params.filter_period).strip():
        conditions.append({"period": {"$eq": str(params.filter_period).strip()}})


def build_index_filter(**kwargs: Any) -> IndexFilter:
    """Build a neutral metadata filter AST (Chroma-compatible shape)."""
    params = IndexFilterParams(**kwargs)
    if params.require_org_id and not (params.org_id and str(params.org_id).strip()):
        raise OrgIsolationError(ORG_ID_REQUIRED_MSG)
    conditions: list[dict[str, Any]] = []
    _append_org_filter(conditions, params.org_id)
    _append_project_filters(conditions, project_scope=params.project_scope)
    _append_metadata_filters(conditions, params)
    allowed_tag_keys = resolve_allowed_corpus_tag_keys()
    tag_filters: dict[str, str | None] = {
        "team": params.filter_team,
        "doc_year": params.filter_doc_year,
        "corpus_type": params.filter_corpus_type,
        "business_unit": params.filter_business_unit,
    }
    if params.filter_corpus_tags:
        for key, value in params.filter_corpus_tags.items():
            name = str(key).strip()
            if name:
                tag_filters[name] = str(value).strip() if value else None
    _append_tag_filters(conditions, tag_filters, allowed_keys=allowed_tag_keys)
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}
