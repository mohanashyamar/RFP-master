"""SQLite fallback helpers for per-project connector sources, runs, and synced items."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from local_rag.project.loader import project_dir

_SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS connector_sources (
    connector_id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    connector_type TEXT NOT NULL,
    name TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    credentials_enc TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    sync_interval_minutes INTEGER NOT NULL DEFAULT 0,
    cursor_json TEXT NOT NULL DEFAULT '{}',
    last_sync_status TEXT NOT NULL DEFAULT 'never',
    last_sync_at TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_connector_sources_org_project
    ON connector_sources (org_id, project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS connector_sync_runs (
    run_id TEXT PRIMARY KEY,
    connector_id TEXT NOT NULL REFERENCES connector_sources(connector_id) ON DELETE CASCADE,
    org_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed',
    full_sync INTEGER NOT NULL DEFAULT 0,
    items_seen INTEGER NOT NULL DEFAULT 0,
    items_added INTEGER NOT NULL DEFAULT 0,
    items_updated INTEGER NOT NULL DEFAULT 0,
    items_skipped INTEGER NOT NULL DEFAULT 0,
    items_deleted INTEGER NOT NULL DEFAULT 0,
    errors_json TEXT NOT NULL DEFAULT '[]',
    duration_ms INTEGER NOT NULL DEFAULT 0,
    triggered_by TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_connector_sync_runs_connector
    ON connector_sync_runs (org_id, project_id, connector_id, started_at DESC);

CREATE TABLE IF NOT EXISTS connector_synced_items (
    item_id TEXT PRIMARY KEY,
    connector_id TEXT NOT NULL REFERENCES connector_sources(connector_id) ON DELETE CASCADE,
    org_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    content_hash TEXT NOT NULL DEFAULT '',
    doc_name TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    visibility TEXT NOT NULL DEFAULT 'open',
    acl_json TEXT NOT NULL DEFAULT '{}',
    last_synced_at TEXT NOT NULL,
    UNIQUE(connector_id, external_id)
);
CREATE INDEX IF NOT EXISTS idx_connector_synced_items_lookup
    ON connector_synced_items (org_id, project_id, connector_id, external_id);
"""


def _sqlite_path(project_id: str) -> Path:
    root = project_dir(project_id)
    root.mkdir(parents=True, exist_ok=True)
    return root / "connectors.db"


@contextmanager
def sqlite_conn(project_id: str) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(_sqlite_path(project_id)), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(_SQLITE_SCHEMA)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def parse_json_field(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default
