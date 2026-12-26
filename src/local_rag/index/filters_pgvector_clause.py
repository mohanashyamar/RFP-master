"""SQL clause helpers for pgvector index filter translation."""

from __future__ import annotations

from typing import Any

from local_rag.index.vector_validation import validate_in_values

_TABLE_COLUMNS = frozenset({"org_id", "project_id", "source", "content_hash", "collection"})
_KNOWN_OPS = frozenset({"$eq", "$in", "$contains"})


def translate_logical_clause(
    clause: dict[str, Any],
    *,
    op_key: str,
    joiner: str,
    empty_sql: str,
    table_alias: str,
    translate_clause,
) -> tuple[str, list[Any]]:
    raw_items = clause.get(op_key)
    if raw_items is None:
        return empty_sql, []
    if not isinstance(raw_items, list):
        return "FALSE", []
    parts: list[str] = []
    params: list[Any] = []
    for item in raw_items:
        if not isinstance(item, dict):
            return "FALSE", []
        sql, bind = translate_clause(item, table_alias=table_alias)
        parts.append(f"({sql})")
        params.extend(bind)
    if not parts:
        return empty_sql, []
    return f" {joiner} ".join(parts), params


def translate_table_predicate(
    key: str,
    predicate: dict[str, Any],
    *,
    table_alias: str,
) -> tuple[str | None, list[Any]]:
    if not predicate or any(op not in _KNOWN_OPS for op in predicate):
        return "FALSE", []
    column = f"{table_alias}.{key}"
    clauses: list[str] = []
    params: list[Any] = []
    for op in sorted(predicate):
        if op == "$eq":
            clauses.append(f"{column} = %s")
            params.append(predicate["$eq"])
        elif op == "$in":
            values = validate_in_values(predicate.get("$in"), field=key, op="$in")
            if not values:
                return "FALSE", []
            placeholders = ", ".join(["%s"] * len(values))
            clauses.append(f"{column} IN ({placeholders})")
            params.extend(values)
        else:
            return "FALSE", []
    if not clauses:
        return "FALSE", []
    return " AND ".join(clauses), params


def translate_metadata_predicate(
    key: str,
    predicate: dict[str, Any],
    *,
    table_alias: str,
) -> tuple[str | None, list[Any]]:
    if not predicate or any(op not in _KNOWN_OPS for op in predicate):
        return "FALSE", []
    clauses: list[str] = []
    params: list[Any] = []
    for op in sorted(predicate):
        if op == "$eq":
            if key == "type":
                clauses.append(f"lower({table_alias}.metadata->>%s) = %s")
                params.extend([key, str(predicate["$eq"]).lower()])
            else:
                clauses.append(f"{table_alias}.metadata->>%s = %s")
                params.extend([key, str(predicate["$eq"])])
        elif op == "$contains":
            needle = str(predicate["$contains"]).strip()
            clauses.append(
                f"((jsonb_typeof({table_alias}.metadata->%s) = 'array' "
                f"AND EXISTS (SELECT 1 FROM jsonb_array_elements_text({table_alias}.metadata->%s) AS _elem "
                f"WHERE lower(btrim(_elem)) = lower(%s))) "
                f"OR (jsonb_typeof({table_alias}.metadata->%s) <> 'array' "
                f"AND EXISTS (SELECT 1 FROM unnest(string_to_array(COALESCE({table_alias}.metadata->>%s, ''), ',')) AS _part "
                f"WHERE lower(btrim(_part)) = lower(%s))))"
            )
            params.extend([key, key, needle, key, key, needle])
        elif op == "$in":
            values = validate_in_values(predicate.get("$in"), field=key, op="$in")
            if not values:
                return "FALSE", []
            placeholders = ", ".join(["%s"] * len(values))
            clauses.append(f"{table_alias}.metadata->>%s IN ({placeholders})")
            params.append(key)
            params.extend(str(value) for value in values)
        else:
            return "FALSE", []
    if not clauses:
        return "FALSE", []
    return " AND ".join(clauses), params


def translate_field_predicate(
    key: str,
    predicate: dict[str, Any],
    *,
    table_alias: str,
) -> tuple[str | None, list[Any]]:
    if key in _TABLE_COLUMNS:
        return translate_table_predicate(key, predicate, table_alias=table_alias)
    return translate_metadata_predicate(key, predicate, table_alias=table_alias)
