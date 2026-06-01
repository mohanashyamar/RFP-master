"""Project manifest storage abstraction."""

from __future__ import annotations

import os
from typing import Protocol, runtime_checkable

from local_rag.project.manifest import ProjectManifest


@runtime_checkable
class ProjectStore(Protocol):
    def load(self, project_id: str) -> ProjectManifest | None:
        ...

    def save(
        self,
        manifest: ProjectManifest,
        *,
        expected_version: int | None = None,
    ) -> None:
        ...

    def list_ids(self) -> list[str]:
        ...

    def delete(self, project_id: str) -> None:
        ...


_project_store: ProjectStore | None = None


def resolve_project_store() -> ProjectStore:
    global _project_store
    backend = os.getenv("PROJECT_STORE", "yaml").strip().lower()
    if backend == "postgres":
        if _project_store is None:
            from local_rag.project.postgres_store import PostgresProjectStore

            _project_store = PostgresProjectStore()
        return _project_store
    from local_rag.project.yaml_store import YamlProjectStore

    return YamlProjectStore()
