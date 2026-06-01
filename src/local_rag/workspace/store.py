"""Workspace manifest storage abstraction."""

from __future__ import annotations

import os
from typing import Protocol, runtime_checkable

from local_rag.workspace.schema import WorkspaceManifest


@runtime_checkable
class WorkspaceStore(Protocol):
    def load(self, *, create_if_missing: bool = True) -> WorkspaceManifest:
        ...

    def save(
        self,
        manifest: WorkspaceManifest,
        *,
        expected_version: int | None = None,
    ) -> None:
        ...


_workspace_store: WorkspaceStore | None = None


def resolve_workspace_store() -> WorkspaceStore:
    global _workspace_store
    backend = os.getenv("PROJECT_STORE", "yaml").strip().lower()
    if backend == "postgres":
        if _workspace_store is None:
            from local_rag.workspace.postgres_store import PostgresWorkspaceStore

            _workspace_store = PostgresWorkspaceStore()
        return _workspace_store
    from local_rag.workspace.yaml_store import YamlWorkspaceStore

    return YamlWorkspaceStore()
