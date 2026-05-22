"""Load and save platform / library design YAML."""

from __future__ import annotations

from pathlib import Path

from local_rag import config
from local_rag.design.schema import (
    LIBRARY_DESIGN_FILENAME,
    PLATFORM_DESIGN_FILENAME,
    LibraryDesign,
    PlatformDesign,
    default_platform_design,
)
from local_rag.project.io import dumps_manifest, loads_manifest
from local_rag.workspace.schema import WORKSPACE_DIR_NAME

WORKSPACE_ROOT = config.PROJECT_ROOT / "projects" / WORKSPACE_DIR_NAME


def platform_design_path() -> Path:
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    return WORKSPACE_ROOT / PLATFORM_DESIGN_FILENAME


def library_design_path(project_id: str) -> Path:
    return config.PROJECT_ROOT / "projects" / project_id / LIBRARY_DESIGN_FILENAME


def load_platform_design(*, create_if_missing: bool = True) -> PlatformDesign:
    path = platform_design_path()
    if not path.is_file():
        if not create_if_missing:
            raise FileNotFoundError("platform.design.yaml not found")
        design = default_platform_design()
        save_platform_design(design)
        return design
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8").strip()) or {}
    return PlatformDesign.from_dict(data if isinstance(data, dict) else {})


def save_platform_design(design: PlatformDesign) -> Path:
    path = platform_design_path()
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
                "context_profile": "rfp",
                "prompts": {
                    "answer_system": "",
                    "user_template": "{{context}}\n\nQuestion: {{question}}",
                },
            },
            "connect": {"mcp": True},
        },
        overrides={"embedding": None, "rerank": None},
    )
