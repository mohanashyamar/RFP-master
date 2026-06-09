"""Postgres workspace store."""

from __future__ import annotations

import json

from local_rag.db.errors import ConcurrentUpdateError
from local_rag.db.postgres import ensure_schema, get_postgres_connection
from local_rag.db.workspace_persist import (
    attach_normalized_parts,
    manifest_to_slim_dict,
    replace_nodes,
    replace_stale_projects,
)
from local_rag.workspace.schema import WorkspaceManifest


class PostgresWorkspaceStore:
    def load(self, *, create_if_missing: bool = True) -> WorkspaceManifest:
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            row = conn.execute(
                "SELECT manifest, version FROM workspace_manifest WHERE id = 1"
            ).fetchone()
            if row is None:
                if not create_if_missing:
                    raise FileNotFoundError("workspace manifest not found")
                from local_rag.workspace.migrate import adopt_legacy_projects

                manifest = adopt_legacy_projects()
                self.save(manifest)
                return manifest
            payload, version = row[0], int(row[1] or 1)
            if isinstance(payload, str):
                payload = json.loads(payload)
            manifest = WorkspaceManifest.from_dict(dict(payload))
            attach_normalized_parts(manifest, conn)
            manifest.db_version = version
            return manifest

    def save(
        self,
        manifest: WorkspaceManifest,
        *,
        expected_version: int | None = None,
    ) -> int:
        slim = json.dumps(manifest_to_slim_dict(manifest))
        expected = expected_version if expected_version is not None else manifest.db_version
        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            if expected is not None:
                updated = conn.execute(
                    """
                    UPDATE workspace_manifest
                    SET manifest = %s::jsonb,
                        version = version + 1,
                        updated_at = NOW()
                    WHERE id = 1 AND version = %s
                    RETURNING version
                    """,
                    (slim, expected),
                ).fetchone()
                if updated is None:
                    raise ConcurrentUpdateError(
                        f"workspace manifest version {expected} is stale"
                    )
                new_version = int(updated[0])
            else:
                row = conn.execute(
                    """
                    INSERT INTO workspace_manifest (id, manifest, version)
                    VALUES (1, %s::jsonb, 1)
                    ON CONFLICT (id) DO UPDATE
                    SET manifest = EXCLUDED.manifest,
                        version = workspace_manifest.version + 1,
                        updated_at = NOW()
                    RETURNING version
                    """,
                    (slim,),
                ).fetchone()
                new_version = int(row[0])
            replace_nodes(conn, manifest.nodes)
            replace_stale_projects(conn, manifest.metadata_stale_projects)
            conn.commit()
            manifest.db_version = new_version
            return new_version
