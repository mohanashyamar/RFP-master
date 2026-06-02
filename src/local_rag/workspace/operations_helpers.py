"""Helpers for workspace structure operations (keeps operations.py complexity low)."""

from __future__ import annotations

from typing import Any

from local_rag.project.loader import load_manifest
from local_rag.workspace.metadata_stale import is_metadata_stale
from local_rag.workspace.schema import StructureNode, WorkspaceManifest


def library_index_summary(project_id: str) -> dict[str, Any]:
    proj = load_manifest(project_id)
    if proj is None:
        return {"status": "missing_manifest", "metadata_stale": False}
    fp = proj.index_fingerprint or {}
    indexed = bool(fp.get("ingested_at"))
    stale = is_metadata_stale(project_id)
    if stale and indexed:
        status = "stale"
    elif indexed:
        status = "indexed"
    else:
        status = "empty"
    return {
        "chunk_count": fp.get("chunk_count", 0),
        "last_indexed": fp.get("ingested_at"),
        "status": status,
        "metadata_stale": stale,
    }


def node_dict_with_summary(manifest: WorkspaceManifest, node: StructureNode) -> dict[str, Any]:
    item = node.to_dict()
    if manifest.is_library_node(node) and node.project_id:
        item["summary"] = library_index_summary(node.project_id)
    return item


def organization_meta_for_response(
    manifest: WorkspaceManifest,
    org_id: str | None,
) -> dict[str, Any]:
    if org_id is None:
        return dict(manifest.organization)
    record = manifest.organization_by_id(org_id)
    if record is not None:
        return record.to_dict()
    return dict(manifest.organization)


def validate_manifest_or_raise(manifest: WorkspaceManifest) -> None:
    from local_rag.workspace.validator import validate_workspace

    issues = validate_workspace(manifest)
    blocking = [i for i in issues if i.severity == "block"]
    if blocking:
        raise ValueError(blocking[0].message)


def sync_project_corpus_tags_from_structure(project_id: str) -> None:
    """Align kb.project.yaml corpus.tags with the collection node's inherited default_tags."""
    from local_rag.ingest.corpus_tags import ALLOWED_CORPUS_TAG_KEYS
    from local_rag.project.loader import load_manifest, save_manifest
    from local_rag.workspace.loader import load_workspace
    from local_rag.workspace.structure_floating import STRUCTURE_FLOATING_TAG

    ws = load_workspace()
    node = next((n for n in ws.nodes if n.project_id == project_id), None)
    if node is None:
        return
    tag_slice = {
        str(k): str(v).strip()
        for k, v in (node.default_tags or {}).items()
        if k in ALLOWED_CORPUS_TAG_KEYS and k != STRUCTURE_FLOATING_TAG and v
    }
    manifest = load_manifest(project_id)
    if manifest is None:
        return
    corpus = dict(manifest.corpus or {})
    corpus["tags"] = tag_slice
    manifest.corpus = corpus
    save_manifest(manifest)


def retag_projects_after_structure_change(project_ids: list[str]) -> None:
    """Best-effort metadata refresh after reparent; never raises."""
    from local_rag.logger import log
    from local_rag.project.loader import apply_project, load_manifest
    from local_rag.workspace.metadata_stale import clear_metadata_stale, mark_metadata_stale

    unique = sorted(set(project_ids))
    if not unique:
        return
    for project_id in unique:
        try:
            sync_project_corpus_tags_from_structure(project_id)
        except Exception as exc:
            log.warning("corpus.tags sync failed for %s: %s", project_id, exc)
    try:
        from local_rag.org.metadata_ops import retag_project_ids

        retag_project_ids(unique)
        clear_metadata_stale(unique)
    except Exception as exc:
        log.warning("Retag after structure change failed (marked stale): %s", exc)
        mark_metadata_stale(unique)
    for project_id in unique:
        try:
            proj_manifest = load_manifest(project_id)
            if proj_manifest is not None:
                apply_project(proj_manifest, sync_process_runtime=True)
        except Exception as exc:
            log.warning(
                "apply_project after structure change failed for %s: %s",
                project_id,
                exc,
            )
            mark_metadata_stale([project_id])
