"""Translate neutral index filters to pgvector SQL predicates."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter


def translate_index_filter_to_sql(
    filters: IndexFilter,
    *,
    table_alias: str = "c",
) -> tuple[str, list[Any]]:
    """Return SQL WHERE fragment (without WHERE keyword) and bind parameters."""
    if filters is None:
        return "TRUE", []
    return _translate_clause(filters, table_alias=table_alias)


def _translate_clause(clause: dict[str, Any], *, table_alias: str) -> tuple[str, list[Any]]:
    if "$and" in clause:
        parts: list[str] = []
        params: list[Any] = []
        for item in clause.get("$and") or []:
            if not isinstance(item, dict):
                continue
            sql, bind = _translate_clause(item, table_alias=table_alias)
            parts.append(f"({sql})")
            params.extend(bind)
        if not parts:
            return "TRUE", []
        return " AND ".join(parts), params
    if "$or" in clause:
        parts = []
        params = []
        for item in clause.get("$or") or []:
            if not isinstance(item, dict):
                continue
            sql, bind = _translate_clause(item, table_alias=table_alias)
            parts.append(f"({sql})")
            params.extend(bind)
        if not parts:
            return "FALSE", []
        return " OR ".join(parts), params
    parts = []
    params: list[Any] = []
    for key, predicate in clause.items():
        if key in {"$and", "$or"}:
            continue
        if not isinstance(predicate, dict):
            continue
        if key in {"org_id", "project_id", "source", "content_hash", "collection"}:
            column = f"{table_alias}.{key}"
            if "$eq" in predicate:
                parts.append(f"{column} = %s")
                params.append(predicate["$eq"])
            elif "$in" in predicate:
                values = predicate.get("$in") or []
                if not values:
                    parts.append("FALSE")
                else:
                    placeholders = ", ".join(["%s"] * len(values))
                    parts.append(f"{column} IN ({placeholders})")
                    params.extend(values)
            continue
        if "$eq" in predicate:
            parts.append(f"{table_alias}.metadata->>%s = %s")
            params.extend([key, predicate["$eq"]])
        elif "$contains" in predicate:
            parts.append(f"{table_alias}.metadata->>%s ILIKE %s")
            params.extend([key, f"%{predicate['$contains']}%"])
        elif "$in" in predicate:
            values = predicate.get("$in") or []
            if not values:
                parts.append("FALSE")
            else:
                placeholders = ", ".join(["%s"] * len(values))
                parts.append(f"{table_alias}.metadata->>%s IN ({placeholders})")
                params.append(key)
                params.extend(values)
    if not parts:
        return "TRUE", []
    return " AND ".join(parts), params


def _column_for_key(key: str, *, table_alias: str) -> str:
    _ = key, table_alias
    raise NotImplementedError
