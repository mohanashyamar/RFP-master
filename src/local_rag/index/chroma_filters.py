"""Build ChromaDB ``where`` clauses for retrieval (kernel; API passes string filters)."""

from __future__ import annotations

from local_rag.ingest.corpus_tags import ALLOWED_CORPUS_TAG_KEYS


def build_chroma_where(
    *,
    filter_source: str | None = None,
    filter_doc_type: str | None = None,
    filter_team: str | None = None,
    filter_doc_year: str | None = None,
    filter_corpus_type: str | None = None,
    filter_business_unit: str | None = None,
    project_id: str | None = None,
    project_ids: list[str] | None = None,
) -> dict | None:
    """Combine metadata filters; returns None when unrestricted."""
    conditions: list[dict] = []
    if project_id:
        conditions.append({"project_id": {"$eq": project_id}})
    elif project_ids:
        ids = [pid for pid in project_ids if pid]
        if len(ids) == 1:
            conditions.append({"project_id": {"$eq": ids[0]}})
        elif len(ids) > 1:
            conditions.append({"project_id": {"$in": ids}})
    if filter_source:
        conditions.append({"source": {"$eq": filter_source}})
    if filter_doc_type:
        conditions.append({"type": {"$eq": filter_doc_type.lower()}})
    tag_filters = {
        "team": filter_team,
        "doc_year": filter_doc_year,
        "corpus_type": filter_corpus_type,
        "business_unit": filter_business_unit,
    }
    for key, value in tag_filters.items():
        if key not in ALLOWED_CORPUS_TAG_KEYS:
            continue
        if value and str(value).strip():
            conditions.append({key: {"$eq": str(value).strip()}})
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}
