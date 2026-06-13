"""Load and save platform / library design YAML."""

from __future__ import annotations

from pathlib import Path

from local_rag.design.schema import (
    LIBRARY_DESIGN_FILENAME,
    PLATFORM_DESIGN_FILENAME,
    LibraryDesign,
    PlatformDesign,
    default_platform_design,
)
from local_rag.project.io import dumps_manifest, loads_manifest
from local_rag.runtime_config.paths import active_project_root
from local_rag.org.context import get_active_org_id
from local_rag.workspace.loader import workspace_root
from local_rag.workspace.migrate import DEFAULT_ORG_ID


def _resolve_org_id(org_id: str | None) -> str:
    return org_id or get_active_org_id() or DEFAULT_ORG_ID


def platform_design_path(org_id: str | None = None) -> Path:
    oid = _resolve_org_id(org_id)
    root = workspace_root() / "orgs" / oid
    root.mkdir(parents=True, exist_ok=True)
    return root / PLATFORM_DESIGN_FILENAME


def legacy_platform_design_path() -> Path:
    return workspace_root() / PLATFORM_DESIGN_FILENAME


def _migrate_legacy_platform_if_needed(org_id: str) -> None:
    legacy = legacy_platform_design_path()
    target = platform_design_path(org_id)
    if legacy.is_file() and not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(legacy.read_text(encoding="utf-8"), encoding="utf-8")


def library_design_path(project_id: str) -> Path:
    return active_project_root() / "projects" / project_id / LIBRARY_DESIGN_FILENAME


def load_platform_design(*, create_if_missing: bool = True, org_id: str | None = None) -> PlatformDesign:
    oid = _resolve_org_id(org_id)
    _migrate_legacy_platform_if_needed(oid)
    path = platform_design_path(oid)
    if not path.is_file():
        if not create_if_missing:
            raise FileNotFoundError("platform.design.yaml not found")
        from local_rag.workspace.loader import load_workspace
        ws = load_workspace()
        record = ws.organization_by_id(oid)
        org_name = record.display_name if record else "My Organization"
        design = default_platform_design(org_name)
        save_platform_design(design, org_id=oid)
        return design
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8").strip()) or {}
    return PlatformDesign.from_dict(data if isinstance(data, dict) else {})


def save_platform_design(design: PlatformDesign, *, org_id: str | None = None) -> Path:
    path = platform_design_path(_resolve_org_id(org_id))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_manifest(design.to_dict()), encoding="utf-8")
    return path


def load_library_design(project_id: str, *, create_if_missing: bool = True) -> LibraryDesign:
    path = library_design_path(project_id)
    if not path.is_file():
        if not create_if_missing:
            raise FileNotFoundError(f"library.design.yaml not found for {project_id}")
        design = default_library_design(project_id)
        save_library_design(design)
        return design
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8").strip()) or {}
    design = LibraryDesign.from_dict(data if isinstance(data, dict) else {})
    if not design.project_id:
        design.project_id = project_id
    return design


def save_library_design(design: LibraryDesign) -> Path:
    if not design.project_id:
        raise ValueError("library design requires project_id")
    path = library_design_path(design.project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_manifest(design.to_dict()), encoding="utf-8")
    return path


def default_library_design(project_id: str) -> LibraryDesign:
    return LibraryDesign(
        project_id=project_id,
        blocks={
            "ingest": {"sources": ["upload", "folder"], "enrich": False},
            "chunk": {"chunk_tokens": 512, "overlap_tokens": 64, "pdf_table_mode": "auto"},
            "retrieve": {"hybrid": True, "filters": True, "variant_mode": "smart"},
            "generator": {
                "enabled": False,
                "credential_ref": None,
                "provider": "",
                "model": "",
                "temperature": 0.2,
                "max_output_tokens": 4096,
                "context_profile": "default",
                "prompts": {
                    "answer_system": "",
                    "user_template": "{{context}}\n\nQuestion: {{question}}",
                },
            },
            "connect": {"mcp": True},
        },
        overrides={"embedding": None, "rerank": None},
    )
