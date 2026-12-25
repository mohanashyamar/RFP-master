"""Save library/platform settings: compile, apply, warm refresh, post-save hints."""

from __future__ import annotations

import os
from typing import Any, Literal

from local_rag.compatibility import resolve_user_status
from local_rag.compatibility.types import CompatibilityIssue
from local_rag.design.compiler import (
    _merge_library_model_blocks,
    compile_all,
    compile_library,
)
from local_rag.design.loader import (
    default_library_design,
    default_platform_design,
    load_library_design,
    load_platform_design,
    save_library_design,
    save_platform_design,
)
from local_rag.design.snapshots import auto_snapshot_on_save
from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.design.validator import validate_library_design
from local_rag.design.versioning import bump_design_version
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.loader import apply_project, load_manifest
from local_rag.project.manifest import ProjectManifest
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import node_org_id
from local_rag.workspace.schema import WorkspaceManifest

PostSaveHint = Literal[
    "ready",
    "warm_restart",
    "reindex_recommended",
    "reindex_required",
    "model_server_reload",
]

_INDEX_REINDEX_REQUIRED = frozenset({"DIMENSION_MISMATCH"})
_INDEX_REINDEX_RECOMMENDED = frozenset({"REINGEST_REQUIRED"})


def _issue_dicts(issues: list[CompatibilityIssue]) -> list[dict[str, str]]:
    return [
        {"code": i.code, "severity": i.severity, "message": i.message}
        for i in issues
    ]


def resolved_models_payload(
    design: LibraryDesign,
    platform: PlatformDesign,
) -> dict[str, Any]:
    embed_block, rerank_block, _, _, _ = _merge_library_model_blocks(design, platform)
    overrides = design.overrides or {}
    embed_id = str(embed_block.get("model_id", "") or "")
    rerank_id = str(rerank_block.get("model_id", "") or "")
    return {
        "embedding": {
            "model_id": embed_id,
            "inherited": not (overrides.get("embedding")),
        },
        "reranker": {
            "model_id": rerank_id,
            "inherited": not (overrides.get("rerank")),
        },
    }


def compute_post_save_hint(
    issues: list[CompatibilityIssue],
    *,
    warm_was_running: bool,
    warm_refreshed: bool,
) -> PostSaveHint:
    codes = {i.code for i in issues}
    severities = {i.code: i.severity for i in issues}
    if codes & _INDEX_REINDEX_REQUIRED:
        return "reindex_required"
    if any(
        code in _INDEX_REINDEX_RECOMMENDED and severities.get(code) == "block"
        for code in codes
    ):
        return "reindex_required"
    if codes & _INDEX_REINDEX_RECOMMENDED:
        return "reindex_recommended"
    if warm_was_running and not warm_refreshed:
        return "warm_restart"
    if resolve_user_status(issues) == "restart_required":
        return "ready"
    return "ready"


def refresh_warm_project(project_id: str) -> bool:
    from local_rag.project_registry import get_project_registry

    registry = get_project_registry()
    if not registry.is_running(project_id):
        return False
    registry.stop(project_id)
    registry.start(project_id)
    return True


def _apply_manifest(manifest: ProjectManifest) -> tuple[list[CompatibilityIssue], str | None]:
    issues = apply_project(manifest, sync_process_runtime=True)
    blocking = [i for i in issues if i.severity == "block"]
    if blocking:
        return issues, resolve_user_status(issues)
    return issues, None


def save_library_settings(
    project_id: str,
    design: LibraryDesign,
) -> dict[str, Any]:
    design.project_id = project_id
    save_library_design(design)
    auto_snapshot_on_save(project_id, design.design_version)
    platform = load_platform_design(org_id=resolve_project_org_context(project_id)[0])
    design_issues = validate_library_design(design, platform)
    if any(i.severity == "block" for i in design_issues):
        return {
            "saved": True,
            "applied": False,
            "project_id": project_id,
            "active": resolved_models_payload(design, platform),
            "issues": _issue_dicts(design_issues),
            "post_save_hint": "ready",
            "status": "blocked",
        }
    oid, _ = resolve_project_org_context(project_id)
    manifest, compile_issues = compile_library(design, platform=platform, org_id=oid)
    if any(i.severity == "block" for i in compile_issues):
        return {
            "saved": True,
            "applied": False,
            "project_id": project_id,
            "active": resolved_models_payload(design, platform),
            "issues": _issue_dicts(compile_issues),
            "post_save_hint": "ready",
            "status": "blocked",
        }
    from local_rag.project_registry import get_project_registry

    registry = get_project_registry()
    warm_was_running = registry.is_running(project_id)
    apply_issues, block_status = _apply_manifest(manifest)
    if block_status:
        return {
            "saved": True,
            "applied": False,
            "project_id": project_id,
            "active": resolved_models_payload(design, platform),
            "issues": _issue_dicts(apply_issues),
            "post_save_hint": "ready",
            "status": block_status,
        }
    warm_refreshed = refresh_warm_project(project_id) if warm_was_running else False
    from api.services.ingest_reindex_flag import evaluate_reindex_after_design_save

    evaluate_reindex_after_design_save(project_id)
    active = resolved_models_payload(design, platform)
    hint = compute_post_save_hint(
        apply_issues,
        warm_was_running=warm_was_running,
        warm_refreshed=warm_refreshed,
    )
    return {
        "saved": True,
        "applied": True,
        "project_id": project_id,
        "active": active,
        "issues": _issue_dicts(apply_issues),
        "post_save_hint": hint,
        "status": resolve_user_status(apply_issues),
        "warm_refreshed": warm_refreshed,
    }


def reset_library_settings(project_id: str) -> dict[str, Any]:
    stored = load_library_design(project_id, create_if_missing=True)
    design = default_library_design(project_id)
    design.design_version = bump_design_version(stored.design_version)
    save_library_design(design)
    result = save_library_settings(project_id, design)
    result["design_version"] = design.design_version
    return result


def _library_ids_for_org(ws: WorkspaceManifest, org_id: str) -> list[str]:
    library_types = set((ws.structure_schema or {}).get("library_types") or ["library"])
    ids: list[str] = []
    for node in ws.nodes:
        if node.type not in library_types or not node.project_id:
            continue
        resolved = node.org_id or node_org_id(node, ws)
        if resolved == org_id:
            ids.append(node.project_id)
    return ids


def save_platform_settings(
    design: PlatformDesign,
    *,
    org_id: str | None,
) -> dict[str, Any]:
    save_platform_design(design, org_id=org_id)
    plat_issues = validate_platform_design(design)
    if any(i.severity == "block" for i in plat_issues):
        return {
            "saved": True,
            "applied": False,
            "issues": _issue_dicts(plat_issues),
            "post_save_hint": "ready",
            "libraries_updated": [],
        }
    compile_result = compile_all(design, org_id=org_id)
    compile_issues = [
        CompatibilityIssue(
            code=str(i.get("code", "")),
            severity=str(i.get("severity", "warn")),
            message=str(i.get("message", "")),
            remediation=str(i.get("remediation", "")),
        )
        for i in (compile_result.get("issues") or [])
        if isinstance(i, dict)
    ]
    from local_rag.org.context import get_active_org_id
    from local_rag.workspace.migrate import DEFAULT_ORG_ID

    oid = org_id or get_active_org_id() or DEFAULT_ORG_ID
    ws = load_workspace(create_if_missing=True)
    library_ids = _library_ids_for_org(ws, oid) or list(
        compile_result.get("libraries_compiled") or []
    )
    applied: list[str] = []
    all_issues: list[CompatibilityIssue] = list(compile_issues)
    for project_id in library_ids:
        manifest = load_manifest(project_id)
        if manifest is None:
            continue
        apply_issues, block_status = _apply_manifest(manifest)
        all_issues.extend(apply_issues)
        if block_status:
            continue
        refresh_warm_project(project_id)
        applied.append(project_id)
    hint = compute_post_save_hint(
        all_issues,
        warm_was_running=False,
        warm_refreshed=False,
    )
    return {
        "saved": True,
        "applied": bool(applied),
        "issues": _issue_dicts(all_issues),
        "post_save_hint": hint,
        "libraries_updated": applied,
        "compile": compile_result,
    }


def reset_platform_settings(*, org_id: str | None) -> dict[str, Any]:
    oid = org_id
    if not oid:
        from local_rag.org.context import get_active_org_id
        from local_rag.workspace.migrate import DEFAULT_ORG_ID

        oid = get_active_org_id() or DEFAULT_ORG_ID
    ws = load_workspace(create_if_missing=True)
    record = ws.organization_by_id(oid)
    org_name = record.display_name if record else "My Organization"
    stored = load_platform_design(org_id=oid)
    design = default_platform_design(org_name)
    design.design_version = bump_design_version(stored.design_version)
    return save_platform_settings(design, org_id=oid)
