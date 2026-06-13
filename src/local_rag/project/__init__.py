"""KB project manifest and loader."""

from local_rag.project.loader import (
    apply_project,
    delete_project,
    duplicate_project,
    export_to_app,
    finalize_ingest_for_active_project,
    finalize_ingest_for_project,
    list_projects,
    load_manifest,
    manifest_to_env_updates,
    project_dir,
    record_ingest_complete,
    save_manifest,
    set_project_models,
    write_project_env,
)
from local_rag.project.manifest import (
    ProjectManifest,
    new_project_manifest,
    validate_project_id,
)

__all__ = [
    "ProjectManifest",
    "apply_project",
    "delete_project",
    "duplicate_project",
    "export_to_app",
    "finalize_ingest_for_active_project",
    "finalize_ingest_for_project",
    "list_projects",
    "load_manifest",
    "manifest_to_env_updates",
    "new_project_manifest",
    "project_dir",
    "record_ingest_complete",
    "save_manifest",
    "set_project_models",
    "validate_project_id",
    "write_project_env",
]
