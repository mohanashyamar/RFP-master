"""Postgres-backed project manifest store."""

from __future__ import annotations

import json

from local_rag.db.errors import ConcurrentUpdateError
from local_rag.db.postgres import ensure_schema, get_postgres_connection
from local_rag.project.manifest import ProjectManifest


class PostgresProjectStore:
    def load(self, project_id: str) -> ProjectManifest | None:
        with get_postgres_connection() as conn:
            ensure_schema(conn)
            row = conn.execute(
                "SELECT manifest, version FROM projects WHERE project_id = %s",
                (project_id,),
            ).fetchone()
            if row is None:
                return None
            payload, version = row[0], int(row[1] or 1)
            if isinstance(payload, str):
                payload = json.loads(payload)
            manifest = ProjectManifest.from_dict(dict(payload))
            manifest.db_version = version
            return manifest

    def save(
        self,
        manifest: ProjectManifest,
        *,
        expected_version: int | None = None,
    ) -> int:
        payload = json.dumps(manifest.to_dict())
        project_id = manifest.project_id
        expected = expected_version if expected_version is not None else manifest.db_version
        with get_postgres_connection() as conn:
            ensure_schema(conn)
            if expected is not None:
                updated = conn.execute(
                    """
                    UPDATE projects
                    SET manifest = %s::jsonb,
                        version = version + 1,
                        updated_at = NOW()
                    WHERE project_id = %s AND version = %s
                    RETURNING version
                    """,
                    (payload, project_id, expected),
                ).fetchone()
                if updated is None:
                    existing = conn.execute(
                        "SELECT 1 FROM projects WHERE project_id = %s",
                        (project_id,),
                    ).fetchone()
                    if existing is None:
                        row = conn.execute(
                            """
                            INSERT INTO projects (project_id, manifest, version)
                            VALUES (%s, %s::jsonb, 1)
                            RETURNING version
                            """,
                            (project_id, payload),
                        ).fetchone()
                    else:
                        raise ConcurrentUpdateError(
                            f"project {project_id!r} version {expected} is stale"
                        )
                else:
                    row = updated
            else:
                row = conn.execute(
                    """
                    INSERT INTO projects (project_id, manifest, version)
                    VALUES (%s, %s::jsonb, 1)
                    ON CONFLICT (project_id) DO UPDATE
                    SET manifest = EXCLUDED.manifest,
                        version = projects.version + 1,
                        updated_at = NOW()
                    RETURNING version
                    """,
                    (project_id, payload),
                ).fetchone()
            new_version = int(row[0])
            conn.commit()
            manifest.db_version = new_version
            return new_version

    def list_ids(self) -> list[str]:
        with get_postgres_connection() as conn:
            ensure_schema(conn)
            rows = conn.execute(
                "SELECT project_id FROM projects ORDER BY project_id"
            ).fetchall()
            return [str(row[0]) for row in rows]

    def delete(self, project_id: str) -> None:
        with get_postgres_connection() as conn:
            ensure_schema(conn)
            conn.execute("DELETE FROM projects WHERE project_id = %s", (project_id,))
            conn.commit()
