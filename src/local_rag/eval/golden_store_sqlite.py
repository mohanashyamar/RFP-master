"""Local per-project SQLite persistence for Golden Evaluation datasets and runs."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator, Sequence

from local_rag.project.loader import project_dir

_SQLITE_LOCKS: dict[str, threading.Lock] = {}
_SQLITE_LOCKS_GUARD = threading.Lock()


def _sqlite_lock(db_path: Path) -> threading.Lock:
    key = str(db_path.resolve())
    with _SQLITE_LOCKS_GUARD:
        lock = _SQLITE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _SQLITE_LOCKS[key] = lock
        return lock


def _sqlite_db_path(project_id: str) -> Path:
    root = project_dir(project_id)
    root.mkdir(parents=True, exist_ok=True)
    return root / "eval_golden.db"


def _ensure_sqlite_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS eval_golden_datasets (
            dataset_id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sqlite_eval_datasets_org_proj
            ON eval_golden_datasets (org_id, project_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS eval_golden_items (
            item_id TEXT PRIMARY KEY,
            dataset_id TEXT NOT NULL REFERENCES eval_golden_datasets(dataset_id) ON DELETE CASCADE,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            question TEXT NOT NULL,
            expected_answer TEXT NOT NULL DEFAULT '',
            expected_sources_json TEXT NOT NULL DEFAULT '[]',
            tags_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sqlite_eval_items_dataset
            ON eval_golden_items (org_id, project_id, dataset_id, created_at ASC);

        CREATE TABLE IF NOT EXISTS eval_golden_runs (
            run_id TEXT PRIMARY KEY,
            dataset_id TEXT NOT NULL REFERENCES eval_golden_datasets(dataset_id) ON DELETE CASCADE,
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'completed',
            top_k INTEGER NOT NULL DEFAULT 5,
            item_count INTEGER NOT NULL DEFAULT 0,
            metrics_json TEXT NOT NULL DEFAULT '{}',
            gate_json TEXT NOT NULL DEFAULT '{}',
            regression_delta_json TEXT,
            items_json TEXT NOT NULL DEFAULT '[]',
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sqlite_eval_runs_org_proj
            ON eval_golden_runs (org_id, project_id, created_at DESC);
        """
    )


@contextmanager
def sqlite_conn(project_id: str) -> Generator[sqlite3.Connection, None, None]:
    path = _sqlite_db_path(project_id)
    with _sqlite_lock(path):
        conn = sqlite3.connect(str(path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            _ensure_sqlite_schema(conn)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def insert_items_sqlite(
    conn: sqlite3.Connection,
    org_id: str,
    project_id: str,
    dataset_id: str,
    items: Sequence[dict[str, Any]],
    now: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for it in items:
        item_id = f"gi_{uuid.uuid4().hex[:16]}"
        conn.execute(
            """
            INSERT INTO eval_golden_items
                (item_id, dataset_id, org_id, project_id, question, expected_answer,
                 expected_sources_json, tags_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
