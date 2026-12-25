"""Create and delete KB projects bound to collection leaves."""

from __future__ import annotations

import shutil
from pathlib import Path

from local_rag.project.loader import (
    list_projects,
    load_manifest,
    project_dir,
    save_manifest,
    write_project_env,
)
from local_rag.project.manifest import new_project_manifest, validate_project_id
from local_rag.workspace.schema import StructureNode, slugify_project_id

ARCHIVE_SUFFIX = ".archived"


def unique_project_id(base_name: str, existing: set[str]) -> str:
    from local_rag.org.storage import canonical_collection_key

    existing_canonical = {canonical_collection_key(pid) for pid in existing}
    base = slugify_project_id(base_name)
    if base not in existing and canonical_collection_key(base) not in existing_canonical:
        validate_project_id(base)
        return base
    for i in range(2, 1000):
        candidate = f"{base}-{i}"[:64]
        if candidate not in existing and canonical_collection_key(candidate) not in existing_canonical:
            validate_project_id(candidate)
            return candidate
    raise ValueError("Could not allocate a unique project_id.")


def create_collection_project(
    node: StructureNode,
    *,
    embedding_model: str | None = None,
    reranker_model: str | None = None,
) -> str:
    """Create kb.project.yaml and project dirs for a collection node."""
    if not node.project_id:
        raise ValueError("Collection node requires project_id")
    validate_project_id(node.project_id)
    if load_manifest(node.project_id) is not None:
        raise FileExistsError(f"Project already exists: {node.project_id}")
    from local_rag.org.storage import assert_no_collection_name_collision

    assert_no_collection_name_collision(node.project_id, list_projects())
    org_id = node.org_id
    manifest = new_project_manifest(
        node.project_id,
        display_name=node.display_name,
        embedding_model=embedding_model,
        reranker_model=reranker_model,
        org_id=org_id,
    )
    tags = dict(node.default_tags)
    if tags:
        manifest.corpus = {**(manifest.corpus or {}), "tags": tags}
    save_manifest(manifest)
    write_project_env(manifest)
    root = project_dir(node.project_id)
    root.mkdir(parents=True, exist_ok=True)
    (root / "data").mkdir(exist_ok=True)
    (root / "uploads").mkdir(exist_ok=True)
    return node.project_id


def delete_collection_project(
    project_id: str,
    *,
    hard: bool = True,
) -> None:
    """Remove project directory from disk."""
    validate_project_id(project_id)
    root = project_dir(project_id)
    if not root.is_dir():
        return
    if hard:
        shutil.rmtree(root, ignore_errors=True)
    else:
        archive = root.parent / f"{project_id}.archived"
        if archive.exists():
            shutil.rmtree(archive, ignore_errors=True)
        root.rename(archive)


def _archive_dir(project_id: str) -> Path:
    return project_dir(project_id).parent / f"{project_id}{ARCHIVE_SUFFIX}"


def list_archived_projects() -> list[str]:
    """Return project_ids that have a soft-deleted ``<id>.archived`` directory."""
    root = project_dir("_placeholder").parent
    if not root.is_dir():
        return []
    archived: list[str] = []
    suffix_len = len(ARCHIVE_SUFFIX)
    for entry in root.iterdir():
        if not entry.is_dir() or not entry.name.endswith(ARCHIVE_SUFFIX):
            continue
        project_id = entry.name[:-suffix_len]
        try:
            validate_project_id(project_id)
        except ValueError:
            continue
        if (entry / "kb.project.yaml").is_file():
            archived.append(project_id)
    return sorted(archived)


def restore_collection_project(project_id: str) -> None:
    """Restore a soft-deleted project directory from ``<id>.archived``."""
    validate_project_id(project_id)
    live = project_dir(project_id)
    archive = _archive_dir(project_id)
    if not archive.is_dir():
        raise FileNotFoundError(f"No archived project: {project_id}")
    if live.exists():
        raise FileExistsError(f"Active project already exists: {project_id}")
    archive.rename(live)
