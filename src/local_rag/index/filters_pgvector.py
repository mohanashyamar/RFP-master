"""Translate neutral index filters to pgvector SQL predicates."""

from __future__ import annotations

from typing import Any

from local_rag.index.filters import IndexFilter
from local_rag.index.filters_pgvector_clause import (
    translate_field_predicate,
    translate_logical_clause,
)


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
        return translate_logical_clause(
            clause,
            op_key="$and",
            joiner="AND",
            empty_sql="TRUE",
            table_alias=table_alias,
            translate_clause=_translate_clause,
        )
    if "$or" in clause:
        return translate_logical_clause(
            clause,
            op_key="$or",
            joiner="OR",
            empty_sql="FALSE",
            table_alias=table_alias,
            translate_clause=_translate_clause,
        )
    parts: list[str] = []
    params: list[Any] = []
    for key, predicate in clause.items():
        if key in {"$and", "$or"}:
            continue
        if not isinstance(predicate, dict):
            return "FALSE", []
        sql, bind = translate_field_predicate(key, predicate, table_alias=table_alias)
        if sql is None:
            continue
        parts.append(sql)
        params.extend(bind)
    if not parts:
        return "TRUE", []
    return " AND ".join(parts), params
