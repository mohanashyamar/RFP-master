"""Backfill projects.org_id from manifests and workspace nodes."""

from __future__ import annotations

from typing import Any

from local_rag.logger import log


def repair_project_org_ids(conn: Any) -> None:
    """Fill missing project org ids. Rows with no org stay platform-only."""
    row = conn.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'projects' AND column_name = 'org_id'
        """
    ).fetchone()
    if row is None:
        return
    conn.execute(
        """
        UPDATE projects
        SET org_id = NULLIF(BTRIM(manifest->>'org_id'), '')
        WHERE org_id IS NULL
          AND NULLIF(BTRIM(manifest->>'org_id'), '') IS NOT NULL
        """
    )
    conn.execute(
        """
        UPDATE projects
        SET org_id = NULLIF(BTRIM(manifest->'index'->>'tenant'), '')
        WHERE org_id IS NULL
          AND NULLIF(BTRIM(manifest->'index'->>'tenant'), '') IS NOT NULL
        """
    )
    conn.execute(
        """
        UPDATE projects AS p
        SET org_id = wn.org_id
        FROM workspace_nodes AS wn
        WHERE p.org_id IS NULL
          AND wn.project_id = p.project_id
          AND wn.org_id IS NOT NULL
          AND BTRIM(wn.org_id) <> ''
        """
    )
    log.info("[db] repaired project org_id values from manifests and workspace nodes")
