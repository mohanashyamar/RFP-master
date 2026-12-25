"""Persistence layer for Golden Evaluation datasets, Q&A items, and runs.

Supports both PostgreSQL (when PROJECT_STORE=postgres and DATABASE_URL are set,
using RLS-scoped connections via get_postgres_connection) and local per-project
SQLite storage (<project_dir>/eval_golden.db) for local dev and integration tests.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled
from local_rag.eval.golden_store_sqlite import insert_items_sqlite, sqlite_conn


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _normalize_str_list(values: Any) -> list[str]:
    if not values:
        return []
    if isinstance(values, str):
        return [v.strip() for v in values.split(",") if v.strip()]
    out: list[str] = []
    for item in values:
        text = str(item or "").strip()
        if text:
            out.append(text)
    return out


def normalize_item_input(raw: dict[str, Any]) -> dict[str, Any]:
    question = str(raw.get("question") or "").strip()
    if not question:
        raise ValueError("Each golden item must include a non-empty 'question'.")
    expected_answer = str(raw.get("expected_answer") or "").strip()
    sources = _normalize_str_list(
        raw.get("expected_sources") or raw.get("expected_doc_names") or []
    )
    tags = _normalize_str_list(raw.get("tags") or [])
    return {
        "question": question,
        "expected_answer": expected_answer,
        "expected_sources": sources,
        "tags": tags,
    }


def _row_to_item(row: Any) -> dict[str, Any]:
    return {
        "item_id": str(row["item_id"]),
        "dataset_id": str(row["dataset_id"]),
        "question": str(row["question"]),
        "expected_answer": str(row["expected_answer"] or ""),
        "expected_sources": _parse_json(row["expected_sources_json"], []),
        "tags": _parse_json(row["tags_json"], []),
        "created_at": str(row["created_at"]),
    }


def _row_to_dataset(row: Any, *, item_count: int = 0) -> dict[str, Any]:
    return {
        "dataset_id": str(row["dataset_id"]),
        "org_id": str(row["org_id"]),
        "project_id": str(row["project_id"]),
        "name": str(row["name"]),
        "description": str(row["description"] or ""),
        "created_by": str(row["created_by"] or ""),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "item_count": int(item_count),
    }


def _row_to_run(row: Any, *, include_items: bool = True) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "run_id": str(row["run_id"]),
        "dataset_id": str(row["dataset_id"]),
        "org_id": str(row["org_id"]),
        "project_id": str(row["project_id"]),
        "status": str(row["status"]),
        "top_k": int(row["top_k"]),
        "item_count": int(row["item_count"]),
        "metrics": _parse_json(row["metrics_json"], {}),
        "gate": _parse_json(row["gate_json"], {}),
        "regression_delta": _parse_json(row["regression_delta_json"], None),
        "created_by": str(row["created_by"] or ""),
        "created_at": str(row["created_at"]),
    }
    if include_items:
        payload["items"] = _parse_json(row["items_json"], [])
    return payload


def _insert_items_pg(
    cur: Any,
    org_id: str,
    project_id: str,
    dataset_id: str,
    items: Sequence[dict[str, Any]],
    now: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for it in items:
        item_id = f"gi_{uuid.uuid4().hex[:16]}"
        cur.execute(
            """
            INSERT INTO eval_golden_items
                (item_id, dataset_id, org_id, project_id, question, expected_answer,
                 expected_sources_json, tags_json, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
            """,
            (
                item_id,
                dataset_id,
                org_id,
                project_id,
                it["question"],
                it["expected_answer"],
                json.dumps(it["expected_sources"]),
                json.dumps(it["tags"]),
                now,
            ),
        )
        out.append({"item_id": item_id, "dataset_id": dataset_id, "created_at": now, **it})
    return out


def create_dataset(
    *,
    org_id: str,
    project_id: str,
    name: str,
    description: str = "",
    created_by: str = "",
    initial_items: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Dataset name is required.")
    dataset_id = f"gds_{uuid.uuid4().hex[:16]}"
    now = _now_iso()
    normalized_items = [normalize_item_input(it) for it in initial_items]

    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO eval_golden_datasets
                        (dataset_id, org_id, project_id, name, description, created_by, created_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (dataset_id, org_id, project_id, clean_name, description.strip(), created_by, now, now),
                )
                created_items = _insert_items_pg(cur, org_id, project_id, dataset_id, normalized_items, now)
    else:
        with sqlite_conn(project_id) as conn:
            conn.execute(
                """
                INSERT INTO eval_golden_datasets
                    (dataset_id, org_id, project_id, name, description, created_by, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (dataset_id, org_id, project_id, clean_name, description.strip(), created_by, now, now),
            )
            created_items = insert_items_sqlite(conn, org_id, project_id, dataset_id, normalized_items, now)

    return {
        "dataset_id": dataset_id,
        "org_id": org_id,
        "project_id": project_id,
        "name": clean_name,
        "description": description.strip(),
        "created_by": created_by,
        "created_at": now,
        "updated_at": now,
        "item_count": len(created_items),
        "items": created_items,
    }


def list_datasets(*, org_id: str, project_id: str) -> list[dict[str, Any]]:
    sql_template = """
        SELECT d.*, COALESCE(c.cnt, 0) AS item_count
        FROM eval_golden_datasets d
        LEFT JOIN (
            SELECT dataset_id, COUNT(*) AS cnt
            FROM eval_golden_items
            WHERE org_id = {p} AND project_id = {p}
            GROUP BY dataset_id
        ) c ON c.dataset_id = d.dataset_id
        WHERE d.org_id = {p} AND d.project_id = {p}
        ORDER BY d.created_at DESC
    """
    params = (org_id, project_id, org_id, project_id)
    if is_postgres_store_enabled():
        from psycopg.rows import dict_row

        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql_template.format(p="%s"), params)
                return [_row_to_dataset(r, item_count=r["item_count"]) for r in cur.fetchall()]

    with sqlite_conn(project_id) as conn:
        rows = conn.execute(sql_template.format(p="?"), params).fetchall()
        return [_row_to_dataset(r, item_count=r["item_count"]) for r in rows]


def get_dataset(*, org_id: str, project_id: str, dataset_id: str) -> dict[str, Any] | None:
    if is_postgres_store_enabled():
        from psycopg.rows import dict_row

        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM eval_golden_datasets WHERE dataset_id = %s AND org_id = %s AND project_id = %s",
                    (dataset_id, org_id, project_id),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                cur.execute(
                    "SELECT * FROM eval_golden_items WHERE dataset_id = %s AND org_id = %s AND project_id = %s ORDER BY created_at ASC",
                    (dataset_id, org_id, project_id),
                )
                items = [_row_to_item(r) for r in cur.fetchall()]
    else:
        with sqlite_conn(project_id) as conn:
            row = conn.execute(
                "SELECT * FROM eval_golden_datasets WHERE dataset_id = ? AND org_id = ? AND project_id = ?",
                (dataset_id, org_id, project_id),
            ).fetchone()
            if row is None:
                return None
            item_rows = conn.execute(
                "SELECT * FROM eval_golden_items WHERE dataset_id = ? AND org_id = ? AND project_id = ? ORDER BY created_at ASC",
                (dataset_id, org_id, project_id),
            ).fetchall()
            items = [_row_to_item(r) for r in item_rows]

    ds = _row_to_dataset(row, item_count=len(items))
    ds["items"] = items
    return ds


def delete_dataset(*, org_id: str, project_id: str, dataset_id: str) -> bool:
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM eval_golden_datasets WHERE dataset_id = %s AND org_id = %s AND project_id = %s",
                    (dataset_id, org_id, project_id),
                )
                return bool(cur.rowcount)
    with sqlite_conn(project_id) as conn:
        cur = conn.execute(
            "DELETE FROM eval_golden_datasets WHERE dataset_id = ? AND org_id = ? AND project_id = ?",
            (dataset_id, org_id, project_id),
        )
        return cur.rowcount > 0


def add_items(
    *,
    org_id: str,
    project_id: str,
    dataset_id: str,
    items: Sequence[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    if not items:
        return []
    normalized = [normalize_item_input(it) for it in items]
    now = _now_iso()

    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM eval_golden_datasets WHERE dataset_id = %s AND org_id = %s AND project_id = %s",
                    (dataset_id, org_id, project_id),
                )
                if cur.fetchone() is None:
                    return None
                created = _insert_items_pg(cur, org_id, project_id, dataset_id, normalized, now)
                cur.execute(
                    "UPDATE eval_golden_datasets SET updated_at = %s WHERE dataset_id = %s",
                    (now, dataset_id),
                )
                return created

    with sqlite_conn(project_id) as conn:
        exists = conn.execute(
            "SELECT 1 FROM eval_golden_datasets WHERE dataset_id = ? AND org_id = ? AND project_id = ?",
            (dataset_id, org_id, project_id),
        ).fetchone()
        if exists is None:
            return None
        created = insert_items_sqlite(conn, org_id, project_id, dataset_id, normalized, now)
        conn.execute(
            "UPDATE eval_golden_datasets SET updated_at = ? WHERE dataset_id = ?",
            (now, dataset_id),
        )
        return created


def delete_item(*, org_id: str, project_id: str, dataset_id: str, item_id: str) -> bool:
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM eval_golden_items WHERE item_id = %s AND dataset_id = %s AND org_id = %s AND project_id = %s",
                    (item_id, dataset_id, org_id, project_id),
                )
                return bool(cur.rowcount)
    with sqlite_conn(project_id) as conn:
        cur = conn.execute(
            "DELETE FROM eval_golden_items WHERE item_id = ? AND dataset_id = ? AND org_id = ? AND project_id = ?",
            (item_id, dataset_id, org_id, project_id),
        )
        return cur.rowcount > 0


def save_run(*, org_id: str, project_id: str, run: dict[str, Any]) -> dict[str, Any]:
    run_id = str(run.get("run_id") or f"grun_{uuid.uuid4().hex[:16]}")
    now = str(run.get("created_at") or _now_iso())
    stored = {
        "run_id": run_id,
        "dataset_id": str(run["dataset_id"]),
        "org_id": org_id,
        "project_id": project_id,
        "status": str(run.get("status") or "completed"),
        "top_k": int(run.get("top_k") or 5),
        "item_count": int(run.get("item_count") or len(run.get("items") or [])),
        "metrics": run.get("metrics") or {},
        "gate": run.get("gate") or {},
        "regression_delta": run.get("regression_delta"),
        "items": run.get("items") or [],
        "created_by": str(run.get("created_by") or ""),
        "created_at": now,
    }
    vals = (
        stored["run_id"],
        stored["dataset_id"],
        org_id,
        project_id,
        stored["status"],
        stored["top_k"],
        stored["item_count"],
        json.dumps(stored["metrics"]),
        json.dumps(stored["gate"]),
        json.dumps(stored["regression_delta"]) if stored["regression_delta"] is not None else None,
        json.dumps(stored["items"]),
        stored["created_by"],
        now,
    )
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO eval_golden_runs
                        (run_id, dataset_id, org_id, project_id, status, top_k, item_count,
                         metrics_json, gate_json, regression_delta_json, items_json, created_by, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                    """,
                    vals,
                )
    else:
        with sqlite_conn(project_id) as conn:
            conn.execute(
                """
                INSERT INTO eval_golden_runs
                    (run_id, dataset_id, org_id, project_id, status, top_k, item_count,
                     metrics_json, gate_json, regression_delta_json, items_json, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                vals,
            )
    return stored


def list_runs(
    *,
    org_id: str,
    project_id: str,
    dataset_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    capped = max(1, min(200, int(limit)))
    if dataset_id:
        where_sql = "WHERE org_id = {p} AND project_id = {p} AND dataset_id = {p}"
        params: tuple[Any, ...] = (org_id, project_id, dataset_id, capped)
    else:
        where_sql = "WHERE org_id = {p} AND project_id = {p}"
        params = (org_id, project_id, capped)
    query = f"SELECT * FROM eval_golden_runs {where_sql} ORDER BY created_at DESC LIMIT {{p}}"

    if is_postgres_store_enabled():
        from psycopg.rows import dict_row

        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(query.format(p="%s"), params)
                return [_row_to_run(r, include_items=False) for r in cur.fetchall()]

    with sqlite_conn(project_id) as conn:
        rows = conn.execute(query.format(p="?"), params).fetchall()
        return [_row_to_run(r, include_items=False) for r in rows]


def get_run(*, org_id: str, project_id: str, run_id: str) -> dict[str, Any] | None:
    if is_postgres_store_enabled():
        from psycopg.rows import dict_row

        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM eval_golden_runs WHERE run_id = %s AND org_id = %s AND project_id = %s",
                    (run_id, org_id, project_id),
                )
                row = cur.fetchone()
                return _row_to_run(row, include_items=True) if row is not None else None

    with sqlite_conn(project_id) as conn:
        row = conn.execute(
            "SELECT * FROM eval_golden_runs WHERE run_id = ? AND org_id = ? AND project_id = ?",
            (run_id, org_id, project_id),
        ).fetchone()
        return _row_to_run(row, include_items=True) if row is not None else None


def get_latest_run_for_dataset(
    *,
    org_id: str,
    project_id: str,
    dataset_id: str,
) -> dict[str, Any] | None:
    runs = list_runs(org_id=org_id, project_id=project_id, dataset_id=dataset_id, limit=1)
    return runs[0] if runs else None
