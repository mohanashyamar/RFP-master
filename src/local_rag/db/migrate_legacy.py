"""One-time data migrations from inline DDL era schemas."""

from __future__ import annotations

import json
import os
from typing import Any

from local_rag.logger import log
from local_rag.security.api_key_hash import hash_api_key_secret

_ENV_API_KEYS_MIGRATION = "env_api_keys_v1"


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
    log.info("[db] migration started name=migrate_legacy_api_keys")
    if not _table_has_column(conn, "api_keys", "key_secret"):
        return
    rows = conn.execute(
        "SELECT key_secret, org_scope, label, created_at FROM api_keys"
    ).fetchall()
    conn.execute("DROP TABLE api_keys")
    from local_rag.db.schema_sql import API_KEYS_TABLE

    conn.execute(API_KEYS_TABLE)
    from local_rag.db.organization_store import sync_api_key_orgs

    for key_secret, org_scope, label, created_at in rows:
        wildcard = False
        org_ids: list[str] = []
        if org_scope in ("*", '"*"', '["*"]'):
            wildcard = True
        elif isinstance(org_scope, list):
            org_ids = [str(x).strip() for x in org_scope if str(x).strip() and str(x).strip() != "*"]
        elif isinstance(org_scope, str):
            text = org_scope.strip()
            if text and text != "*":
                org_ids = [text]
        row = conn.execute(
            """
            INSERT INTO api_keys (key_hash, org_scope_wildcard, label, created_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (key_hash) DO NOTHING
            RETURNING id
            """,
            (hash_api_key_secret(str(key_secret)), wildcard, label, created_at),
        ).fetchone()
        if row is not None:
            sync_api_key_orgs(conn, int(row[0]), org_ids, wildcard=wildcard)
    log.info("[db] migration done name=migrate_legacy_api_keys rows=%d", len(rows))


def _env_api_keys_migration_done(conn: Any) -> bool:
    loaded = _load_workspace_manifest_payload(conn)
    if loaded is None:
        return False
    manifest_payload, _version = loaded
    migrations = manifest_payload.get("_app_migrations")
    return isinstance(migrations, list) and _ENV_API_KEYS_MIGRATION in migrations


def _mark_env_api_keys_migration_done(conn: Any) -> None:
    loaded = _load_workspace_manifest_payload(conn)
    if loaded is None:
        conn.execute(
            """
            INSERT INTO workspace_manifest (id, manifest, version)
            VALUES (1, %s::jsonb, 1)
            ON CONFLICT (id) DO UPDATE
            SET manifest = EXCLUDED.manifest
            """,
            (json.dumps({"_app_migrations": [_ENV_API_KEYS_MIGRATION]}),),
        )
        return
    manifest_payload, version = loaded
    migrations = list(manifest_payload.get("_app_migrations") or [])
    if _ENV_API_KEYS_MIGRATION in migrations:
        return
    migrations.append(_ENV_API_KEYS_MIGRATION)
    manifest_payload["_app_migrations"] = migrations
    conn.execute(
        """
        UPDATE workspace_manifest
        SET manifest = %s::jsonb, version = %s
        WHERE id = 1
        """,
        (json.dumps(manifest_payload), version),
    )


def _import_env_api_key(
    conn: Any,
    *,
    secret: str,
    wildcard: bool,
    org_ids: list[str],
    org_roles: dict[str, str],
    label: str,
) -> bool:
    from local_rag.db.organization_store import sync_api_key_orgs

    key_hash = hash_api_key_secret(secret)
    row = conn.execute(
        """
        INSERT INTO api_keys (key_hash, org_scope_wildcard, label)
        VALUES (%s, %s, %s)
        ON CONFLICT (key_hash) DO NOTHING
        RETURNING id
        """,
        (key_hash, wildcard, label),
    ).fetchone()
    if row is None:
        existing = conn.execute(
            "SELECT id FROM api_keys WHERE key_hash = %s",
            (key_hash,),
        ).fetchone()
        if existing is None:
            return False
        key_id = int(existing[0])
    else:
        key_id = int(row[0])
    sync_api_key_orgs(conn, key_id, org_ids, wildcard=wildcard, org_roles=org_roles or None)
    return True


def migrate_env_api_keys_to_postgres(conn: Any) -> None:
    """Import SMARTD_API_KEYS / SMARTD_API_KEY env entries into Postgres once."""
    if _env_api_keys_migration_done(conn):
        return
    raw = os.getenv("SMARTD_API_KEYS", "").strip()
    legacy = os.getenv("SMARTD_API_KEY", "").strip()
    if not raw and not legacy:
        return
    log.info("[db] migration started name=migrate_env_api_keys_to_postgres")
    from local_rag.security.api_key_registry import _parse_scoped_keys

    imported = 0
    seen_secrets: set[str] = set()
    if raw:
        registry, role_maps = _parse_scoped_keys(raw)
        for secret, scope in registry.items():
            wildcard = "*" in scope
            org_ids = sorted(oid for oid in scope if oid != "*")
            if _import_env_api_key(
                conn,
                secret=secret,
                wildcard=wildcard,
                org_ids=org_ids,
                org_roles=role_maps.get(secret, {}),
                label="env-import",
            ):
                imported += 1
            seen_secrets.add(secret)
    if legacy and legacy not in seen_secrets and _import_env_api_key(
        conn,
        secret=legacy,
        wildcard=True,
        org_ids=[],
        org_roles={},
        label="env-import-legacy",
    ):
        imported += 1
    _mark_env_api_keys_migration_done(conn)
    log.info(
        "[db] migration done name=migrate_env_api_keys_to_postgres imported=%d",
        imported,
    )


def _ensure_workspace_version_column(conn: Any) -> None:
    if not _table_has_column(conn, "workspace_manifest", "version"):
        conn.execute(
            "ALTER TABLE workspace_manifest ADD COLUMN IF NOT EXISTS "
            "version INTEGER NOT NULL DEFAULT 1"
        )


def _load_workspace_manifest_payload(conn: Any) -> tuple[dict, int] | None:
    import json

    row = conn.execute(
        "SELECT manifest, version FROM workspace_manifest WHERE id = 1"
    ).fetchone()
    if row is None:
        return None
    manifest_payload, version = row[0], int(row[1] or 1)
    if isinstance(manifest_payload, str):
        manifest_payload = json.loads(manifest_payload)
    if not isinstance(manifest_payload, dict):
        return None
    return manifest_payload, version


def _insert_workspace_node(conn: Any, raw: dict) -> None:
    import json

    node_id = str(raw.get("id", ""))
    if not node_id:
        return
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


def _insert_stale_projects(conn: Any, stale_raw: object) -> None:
    if not isinstance(stale_raw, list):
        return
    for project_id in stale_raw:
        pid = str(project_id).strip()
        if not pid:
            continue
        conn.execute(
            """
            INSERT INTO metadata_stale_projects (project_id)
            VALUES (%s) ON CONFLICT DO NOTHING
            """,
            (pid,),
        )


def migrate_legacy_workspace_nodes(conn: Any) -> None:
    """Split nodes and stale lists out of workspace JSONB when tables are empty."""
    log.info("[db] migration started name=migrate_legacy_workspace_nodes")
    import json

    _ensure_workspace_version_column(conn)
    loaded = _load_workspace_manifest_payload(conn)
    if loaded is None:
        return
    manifest_payload, version = loaded
    node_count = conn.execute("SELECT COUNT(*) FROM workspace_nodes").fetchone()[0]
    if int(node_count) > 0:
        return
    structure = manifest_payload.get("structure") or {}
    node_list = structure.get("nodes") or []
    for raw in node_list:
        if isinstance(raw, dict):
            _insert_workspace_node(conn, raw)
    _insert_stale_projects(conn, manifest_payload.get("metadata_stale_projects") or [])
    slim = _slim_manifest_payload(manifest_payload)
    conn.execute(
        """
        UPDATE workspace_manifest
        SET manifest = %s::jsonb, version = %s
        WHERE id = 1
        """,
        (json.dumps(slim), version),
    )
    log.info("[db] migration done name=migrate_legacy_workspace_nodes rows=%d", len(node_list))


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
