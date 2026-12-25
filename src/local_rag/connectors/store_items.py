"""Persistence for connector sync runs and per-item incremental sync state."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from local_rag.connectors.store_sqlite import parse_json_field, sqlite_conn
from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_sync_run(row: Any) -> dict[str, Any]:
    return {
        "run_id": str(row["run_id"]),
        "connector_id": str(row["connector_id"]),
        "org_id": str(row["org_id"]),
        "project_id": str(row["project_id"]),
        "status": str(row["status"]),
        "full_sync": bool(row["full_sync"]),
        "items_seen": int(row["items_seen"] or 0),
        "items_added": int(row["items_added"] or 0),
        "items_updated": int(row["items_updated"] or 0),
        "items_skipped": int(row["items_skipped"] or 0),
        "items_deleted": int(row["items_deleted"] or 0),
        "errors": parse_json_field(row["errors_json"], []),
        "duration_ms": int(row["duration_ms"] or 0),
        "triggered_by": str(row["triggered_by"] or ""),
        "started_at": str(row["started_at"]),
        "finished_at": str(row["finished_at"]),
    }


def _row_to_synced_item(row: Any) -> dict[str, Any]:
    return {
        "item_id": str(row["item_id"]),
        "connector_id": str(row["connector_id"]),
        "org_id": str(row["org_id"]),
        "project_id": str(row["project_id"]),
        "external_id": str(row["external_id"]),
        "content_hash": str(row["content_hash"] or ""),
        "doc_name": str(row["doc_name"] or ""),
        "title": str(row["title"] or ""),
        "source_url": str(row["source_url"] or ""),
        "visibility": str(row["visibility"] or "open"),
        "acl": parse_json_field(row["acl_json"], {}),
        "last_synced_at": str(row["last_synced_at"]),
    }


def record_sync_run(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    status: str,
    full_sync: bool,
    items_seen: int,
    items_added: int,
    items_updated: int,
    items_skipped: int,
    items_deleted: int,
    errors: list[str],
    duration_ms: int,
    triggered_by: str = "",
    started_at: str | None = None,
    finished_at: str | None = None,
) -> dict[str, Any]:
    run_id = f"sync_{uuid.uuid4().hex[:16]}"
    now = _now_iso()
    start_ts = started_at or now
    end_ts = finished_at or now
    errors_json = json.dumps(list(errors), ensure_ascii=False)

    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.connector_sync_runs (
                        run_id, connector_id, org_id, project_id, status, full_sync,
                        items_seen, items_added, items_updated, items_skipped, items_deleted,
                        errors_json, duration_ms, triggered_by, started_at, finished_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s::jsonb, %s, %s, %s, %s
                    )
                    RETURNING *
                    """,
                    (
                        run_id, connector_id, org_id, project_id, status, bool(full_sync),
                        items_seen, items_added, items_updated, items_skipped, items_deleted,
                        errors_json, duration_ms, triggered_by, start_ts, end_ts,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return _row_to_sync_run(row)

    with sqlite_conn(project_id) as conn:
        conn.execute(
            """
            INSERT INTO connector_sync_runs (
                run_id, connector_id, org_id, project_id, status, full_sync,
                items_seen, items_added, items_updated, items_skipped, items_deleted,
                errors_json, duration_ms, triggered_by, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id, connector_id, org_id, project_id, status, 1 if full_sync else 0,
                items_seen, items_added, items_updated, items_skipped, items_deleted,
                errors_json, duration_ms, triggered_by, start_ts, end_ts,
            ),
        )
        row = conn.execute(
            "SELECT * FROM connector_sync_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
    return _row_to_sync_run(row)


def list_sync_runs(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    limit: int = 25,
) -> list[dict[str, Any]]:
    capped = max(1, min(int(limit), 100))
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM public.connector_sync_runs
                    WHERE org_id = %s AND project_id = %s AND connector_id = %s
                    ORDER BY started_at DESC
                    LIMIT %s
                    """,
                    (org_id, project_id, connector_id, capped),
                )
                rows = cur.fetchall()
        return [_row_to_sync_run(r) for r in rows]

    with sqlite_conn(project_id) as conn:
        rows = conn.execute(
            """
            SELECT * FROM connector_sync_runs
            WHERE org_id = ? AND project_id = ? AND connector_id = ?
            ORDER BY started_at DESC
            LIMIT ?
            """,
            (org_id, project_id, connector_id, capped),
        ).fetchall()
    return [_row_to_sync_run(r) for r in rows]


def list_synced_items_map(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
) -> dict[str, dict[str, Any]]:
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM public.connector_synced_items
                    WHERE org_id = %s AND project_id = %s AND connector_id = %s
                    """,
                    (org_id, project_id, connector_id),
                )
                rows = cur.fetchall()
        return {str(r["external_id"]): _row_to_synced_item(r) for r in rows}

    with sqlite_conn(project_id) as conn:
        rows = conn.execute(
            """
            SELECT * FROM connector_synced_items
            WHERE org_id = ? AND project_id = ? AND connector_id = ?
            """,
            (org_id, project_id, connector_id),
        ).fetchall()
    return {str(r["external_id"]): _row_to_synced_item(r) for r in rows}


def upsert_synced_item(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    external_id: str,
    content_hash: str,
    doc_name: str,
    title: str,
    source_url: str,
    visibility: str,
    acl: dict[str, Any],
) -> None:
    item_id = f"ci_{uuid.uuid4().hex[:16]}"
    now = _now_iso()
    acl_json = json.dumps(acl, ensure_ascii=False, sort_keys=True)

    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.connector_synced_items (
                        item_id, connector_id, org_id, project_id, external_id,
                        content_hash, doc_name, title, source_url, visibility, acl_json, last_synced_at
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s::jsonb, %s
                    )
                    ON CONFLICT (connector_id, external_id) DO UPDATE SET
                        content_hash = EXCLUDED.content_hash,
                        doc_name = EXCLUDED.doc_name,
                        title = EXCLUDED.title,
                        source_url = EXCLUDED.source_url,
                        visibility = EXCLUDED.visibility,
                        acl_json = EXCLUDED.acl_json,
                        last_synced_at = EXCLUDED.last_synced_at
                    """,
                    (
                        item_id, connector_id, org_id, project_id, external_id,
                        content_hash, doc_name, title, source_url, visibility, acl_json, now,
                    ),
                )
            conn.commit()
        return

    with sqlite_conn(project_id) as conn:
        conn.execute(
            """
            INSERT INTO connector_synced_items (
                item_id, connector_id, org_id, project_id, external_id,
                content_hash, doc_name, title, source_url, visibility, acl_json, last_synced_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(connector_id, external_id) DO UPDATE SET
                content_hash = excluded.content_hash,
                doc_name = excluded.doc_name,
                title = excluded.title,
                source_url = excluded.source_url,
                visibility = excluded.visibility,
                acl_json = excluded.acl_json,
                last_synced_at = excluded.last_synced_at
            """,
            (
                item_id, connector_id, org_id, project_id, external_id,
                content_hash, doc_name, title, source_url, visibility, acl_json, now,
            ),
        )


def delete_synced_item(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    external_id: str,
) -> bool:
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM public.connector_synced_items
                    WHERE org_id = %s AND project_id = %s AND connector_id = %s AND external_id = %s
                    """,
                    (org_id, project_id, connector_id, external_id),
                )
                deleted = cur.rowcount > 0
            conn.commit()
        return deleted

    with sqlite_conn(project_id) as conn:
        cur = conn.execute(
            """
            DELETE FROM connector_synced_items
            WHERE org_id = ? AND project_id = ? AND connector_id = ? AND external_id = ?
            """,
            (org_id, project_id, connector_id, external_id),
        )
        return cur.rowcount > 0


def get_synced_item_by_doc_name(
    *,
    org_id: str,
    project_id: str,
    doc_name: str,
    connector_id: str | None = None,
) -> dict[str, Any] | None:
    """Look up connector-synced item metadata (including ACLs) by stored doc_name."""
    clean_doc = (doc_name or "").strip()
    if not clean_doc:
        return None

    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                if connector_id:
                    cur.execute(
                        """
                        SELECT * FROM public.connector_synced_items
                        WHERE org_id = %s AND project_id = %s AND connector_id = %s AND doc_name = %s
                        LIMIT 1
                        """,
                        (org_id, project_id, connector_id, clean_doc),
                    )
                else:
                    cur.execute(
                        """
                        SELECT * FROM public.connector_synced_items
                        WHERE org_id = %s AND project_id = %s AND doc_name = %s
                        LIMIT 1
                        """,
                        (org_id, project_id, clean_doc),
                    )
                row = cur.fetchone()
        return _row_to_synced_item(row) if row is not None else None

    with sqlite_conn(project_id) as conn:
        if connector_id:
            row = conn.execute(
                """
                SELECT * FROM connector_synced_items
                WHERE org_id = ? AND project_id = ? AND connector_id = ? AND doc_name = ?
                LIMIT 1
                """,
                (org_id, project_id, connector_id, clean_doc),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT * FROM connector_synced_items
                WHERE org_id = ? AND project_id = ? AND doc_name = ?
                LIMIT 1
                """,
                (org_id, project_id, clean_doc),
            ).fetchone()
    return _row_to_synced_item(row) if row is not None else None
