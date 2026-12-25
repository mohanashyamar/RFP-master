"""Translate neutral index filters to pgvector SQL predicates."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter
from local_rag.index.filters_pgvector_clause import (
    translate_field_predicate,
    translate_logical_clause,
)
from local_rag.index.vector_validation import MAX_FILTER_DEPTH, validate_filter_key, validate_sql_identifier


def translate_index_filter_to_sql(
    filters: IndexFilter,
    *,
    table_alias: str = "c",
) -> tuple[str, list[Any]]:
    """Return SQL WHERE fragment (without WHERE keyword) and bind parameters."""
    alias = validate_sql_identifier(table_alias, label="table_alias")
    if filters is None:
        return "TRUE", []
    if not isinstance(filters, dict):
        return "FALSE", []
    return _translate_clause(filters, table_alias=alias, depth=0)


def _translate_clause(
    clause: dict[str, Any],
    *,
    table_alias: str,
    depth: int = 0,
) -> tuple[str, list[Any]]:
    if depth > MAX_FILTER_DEPTH:
        raise ValueError(f"Filter nesting depth exceeds maximum ({MAX_FILTER_DEPTH})")
    parts: list[str] = []
    params: list[Any] = []
    if "$and" in clause:
        sql, bind = translate_logical_clause(
            clause,
            op_key="$and",
            joiner="AND",
            empty_sql="TRUE",
            table_alias=table_alias,
            translate_clause=lambda item, *, table_alias: _translate_clause(
                item, table_alias=table_alias, depth=depth + 1
            ),
        )
        parts.append(f"({sql})" if len(clause) > 1 else sql)
        params.extend(bind)
    if "$or" in clause:
        sql, bind = translate_logical_clause(
            clause,
            op_key="$or",
            joiner="OR",
            empty_sql="FALSE",
            table_alias=table_alias,
            translate_clause=lambda item, *, table_alias: _translate_clause(
                item, table_alias=table_alias, depth=depth + 1
            ),
        )
        parts.append(f"({sql})" if len(clause) > 1 else sql)
        params.extend(bind)
    for key, predicate in clause.items():
        if key in {"$and", "$or"}:
            continue
        safe_key = validate_filter_key(key)
        if not isinstance(predicate, dict):
            return "FALSE", []
        sql, bind = translate_field_predicate(safe_key, predicate, table_alias=table_alias)
        if sql is None:
            continue
        parts.append(sql)
        params.extend(bind)
    if not parts:
        return "TRUE", []
    return " AND ".join(parts), params
