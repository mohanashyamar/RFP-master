"""One-time data migrations from inline DDL era schemas."""

from __future__ import annotations

from typing import Any

from local_rag.security.api_key_hash import hash_api_key_secret


def _table_has_column(conn: Any, table: str, column: str) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s AND column_name = %s
        LIMIT 1
        """,
        (table, column),
    ).fetchone()
    return row is not None


def migrate_legacy_api_keys(conn: Any) -> None:
    """Move plaintext key_secret PK rows to key_hash + surrogate id."""
    if not _table_has_column(conn, "api_keys", "key_secret"):
        return
    rows = conn.execute(
        "SELECT key_secret, org_scope, label, created_at FROM api_keys"
    ).fetchall()
    conn.execute("DROP TABLE api_keys")
    from local_rag.db.schema_sql import API_KEYS_TABLE

    conn.execute(API_KEYS_TABLE)
    for key_secret, org_scope, label, created_at in rows:
        conn.execute(
            """
            INSERT INTO api_keys (key_hash, org_scope, label, created_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (key_hash) DO NOTHING
            """,
            (hash_api_key_secret(str(key_secret)), org_scope, label, created_at),
        )


def migrate_legacy_workspace_nodes(conn: Any) -> None:
    """Split nodes and stale lists out of workspace JSONB when tables are empty."""
    import json

    if not _table_has_column(conn, "workspace_manifest", "version"):
        conn.execute(
            "ALTER TABLE workspace_manifest ADD COLUMN IF NOT EXISTS "
            "version INTEGER NOT NULL DEFAULT 1"
        )
    row = conn.execute(
        "SELECT manifest, version FROM workspace_manifest WHERE id = 1"
    ).fetchone()
    if row is None:
        return
    manifest_payload, version = row[0], int(row[1] or 1)
    if isinstance(manifest_payload, str):
        manifest_payload = json.loads(manifest_payload)
    if not isinstance(manifest_payload, dict):
        return
    node_count = conn.execute("SELECT COUNT(*) FROM workspace_nodes").fetchone()[0]
    if int(node_count) > 0:
        return
    structure = manifest_payload.get("structure") or {}
    node_list = structure.get("nodes") or []
    for raw in node_list:
        if not isinstance(raw, dict):
            continue
        node_id = str(raw.get("id", ""))
        if not node_id:
            continue
        conn.execute(
            """
            INSERT INTO workspace_nodes (
                id, type, display_name, parent_id, sort_order,
                project_id, org_id, default_tags, permissions
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                node_id,
                str(raw.get("type", "")),
                str(raw.get("display_name", "")),
                raw.get("parent_id"),
                int(raw.get("sort_order", 0)),
                raw.get("project_id"),
                raw.get("org_id"),
                json.dumps(raw.get("default_tags") or {}),
                json.dumps(raw.get("permissions") or {}),
            ),
        )
    stale_raw = manifest_payload.get("metadata_stale_projects") or []
    if isinstance(stale_raw, list):
        for project_id in stale_raw:
            pid = str(project_id).strip()
            if pid:
                conn.execute(
                    """
                    INSERT INTO metadata_stale_projects (project_id)
                    VALUES (%s) ON CONFLICT DO NOTHING
                    """,
                    (pid,),
                )
    slim = _slim_manifest_payload(manifest_payload)
    conn.execute(
        """
        UPDATE workspace_manifest
        SET manifest = %s::jsonb, version = %s
        WHERE id = 1
        """,
        (json.dumps(slim), version),
    )


def _slim_manifest_payload(payload: dict) -> dict:
    """Drop nodes and stale list from JSONB (stored in normalized tables)."""
    import copy

    out = copy.deepcopy(payload)
    structure = out.get("structure")
    if isinstance(structure, dict):
        structure = dict(structure)
        structure.pop("nodes", None)
        if structure:
            out["structure"] = structure
        else:
            out.pop("structure", None)
    out.pop("metadata_stale_projects", None)
    return out
