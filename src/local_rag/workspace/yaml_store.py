"""YAML workspace store."""

from __future__ import annotations

from local_rag.workspace.loader import _load_workspace_yaml, save_workspace
from local_rag.workspace.schema import WorkspaceManifest


class YamlWorkspaceStore:
    def load(self, *, create_if_missing: bool = True) -> WorkspaceManifest:
        return _load_workspace_yaml(create_if_missing=create_if_missing)

    def save(
        self,
        manifest: WorkspaceManifest,
        *,
        expected_version: int | None = None,
    ) -> None:
        _ = expected_version
        save_workspace(manifest)
