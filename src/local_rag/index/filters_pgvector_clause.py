"""SQL clause helpers for pgvector index filter translation."""

from __future__ import annotations

from typing import Any

_TABLE_COLUMNS = frozenset({"org_id", "project_id", "source", "content_hash", "collection"})


def translate_logical_clause(
    clause: dict[str, Any],
    *,
    op_key: str,
    joiner: str,
    empty_sql: str,
    table_alias: str,
    translate_clause,
) -> tuple[str, list[Any]]:
    parts: list[str] = []
    params: list[Any] = []
    for item in clause.get(op_key) or []:
        if not isinstance(item, dict):
            continue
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
    column = f"{table_alias}.{key}"
    if "$eq" in predicate:
        return f"{column} = %s", [predicate["$eq"]]
    if "$in" not in predicate:
        return "FALSE", []
    values = predicate.get("$in") or []
    if not values:
        return "FALSE", []
    placeholders = ", ".join(["%s"] * len(values))
    return f"{column} IN ({placeholders})", list(values)


def translate_metadata_predicate(
    key: str,
    predicate: dict[str, Any],
    *,
    table_alias: str,
) -> tuple[str | None, list[Any]]:
    if "$eq" in predicate:
        if key == "type":
            return f"lower({table_alias}.metadata->>%s) = %s", [key, str(predicate["$eq"]).lower()]
        return f"{table_alias}.metadata->>%s = %s", [key, str(predicate["$eq"])]
    if "$contains" in predicate:
        needle = str(predicate["$contains"])
        escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        # Array membership for list metadata, substring for legacy comma-joined strings.
        sql = (
            f"((jsonb_typeof({table_alias}.metadata->%s) = 'array' AND {table_alias}.metadata->%s ? %s) "
            f"OR (jsonb_typeof({table_alias}.metadata->%s) <> 'array' AND {table_alias}.metadata->>%s ILIKE %s ESCAPE '\\'))"
        )
        return sql, [key, key, needle, key, key, f"%{escaped}%"]
    if "$in" not in predicate:
        return "FALSE", []
    values = predicate.get("$in") or []
    if not values:
        return "FALSE", []
    placeholders = ", ".join(["%s"] * len(values))
    return f"{table_alias}.metadata->>%s IN ({placeholders})", [key, *[str(value) for value in values]]


def translate_field_predicate(
    key: str,
    predicate: dict[str, Any],
    *,
    table_alias: str,
) -> tuple[str | None, list[Any]]:
    if key in _TABLE_COLUMNS:
        return translate_table_predicate(key, predicate, table_alias=table_alias)
    return translate_metadata_predicate(key, predicate, table_alias=table_alias)
