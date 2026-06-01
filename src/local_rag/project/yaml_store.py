"""YAML filesystem project store (local dev default)."""

from __future__ import annotations

from local_rag.project import loader
from local_rag.project.manifest import ProjectManifest


class YamlProjectStore:
    def load(self, project_id: str) -> ProjectManifest | None:
        return loader.load_manifest(project_id)

    def save(
        self,
        manifest: ProjectManifest,
        *,
        expected_version: int | None = None,
    ) -> None:
        _ = expected_version
        loader.save_manifest(manifest)

    def list_ids(self) -> list[str]:
        return loader.list_projects()

    def delete(self, project_id: str) -> None:
        loader.delete_project(project_id)
