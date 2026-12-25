"""Builder library routes: design CRUD, history snapshots, compile, and apply."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from api.builder_schemas import LibraryDesignBody
from api.deps.org_scope import require_project_admin_in_org, require_project_reader_in_org
from api.openapi_responses import RESPONSE_400, RESPONSE_404, RESPONSE_409, merge_responses
from api.routes.builder_modules.compat import builder_call
from api.routes.builder_modules.shared import DesignSnapshotBody
from local_rag.design.pipeline_generation import generation_status_payload
from local_rag.design.pipeline_topology import execution_order_payload
from local_rag.design.schema import LibraryDesign
from local_rag.design.versioning import format_design_etag

router = APIRouter()

def _platform_for_library(project_id: str) -> Any:
    from local_rag.org.storage import resolve_project_org_context
    oid, _ = resolve_project_org_context(project_id)
    return builder_call("load_platform_design", org_id=oid)


@router.get("/libraries/{project_id}/design")
async def get_library_design(
    response: Response,
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
) -> dict[str, Any]:
    design = builder_call("load_library_design", project_id, create_if_missing=True)
    platform = builder_call("_platform_for_library", project_id)
    response.headers["ETag"] = format_design_etag(design.design_version)
    issues = builder_call("validate_library_design", design, platform)
    return {
        "design": design.to_dict(),
        "design_version": design.design_version,
        "execution_order": execution_order_payload(design),
        **generation_status_payload(design),
        "active": builder_call("resolved_models_payload", design, platform),
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }


@router.put("/libraries/{project_id}/design", responses=merge_responses(RESPONSE_409))
async def put_library_design(
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
    body: LibraryDesignBody,
    compile_after: Annotated[bool, Query(alias="compile")] = True,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
    force: Annotated[bool, Query(description="Overwrite server design without version check")] = False,
) -> dict[str, Any]:
    incoming = LibraryDesign.from_dict(body.design)
    design = builder_call("_prepare_library_design_save", 
        project_id,
        incoming,
        if_match=if_match,
        force=force,
    )
    if not compile_after:
        platform = builder_call("_platform_for_library", project_id)
        issues = builder_call("validate_library_design", design, platform)
        builder_call("save_library_design", design)
        return {
            "saved": True,
            "applied": False,
            "project_id": project_id,
            "active": builder_call("resolved_models_payload", design, platform),
            "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
            "post_save_hint": "ready",
            "design_version": design.design_version,
        }
    result = builder_call("save_library_settings", project_id, design)
    result["design_version"] = design.design_version
    return result


@router.post("/libraries/{project_id}/design/reset", responses=RESPONSE_404)
async def post_reset_library_design(
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
) -> dict[str, Any]:
    return builder_call("reset_library_settings", project_id)


@router.get("/libraries/{project_id}/design/history")
async def get_library_design_history(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
) -> dict[str, Any]:
    from local_rag.design.snapshots import list_library_design_snapshots
    return {
        "project_id": project_id,
        "snapshots": list_library_design_snapshots(project_id),
    }


@router.post("/libraries/{project_id}/design/snapshot")
async def post_library_design_snapshot(
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
    body: DesignSnapshotBody,
) -> dict[str, Any]:
    from local_rag.design.snapshots import create_library_design_snapshot
    design = builder_call("load_library_design", project_id, create_if_missing=True)
    meta = create_library_design_snapshot(
        project_id,
        design.to_dict(),
        name=body.name,
        design_version=design.design_version,
    )
    return {"project_id": project_id, **meta}


@router.get("/libraries/{project_id}/design/history/{snapshot_id}", responses=RESPONSE_404)
async def get_library_design_history_snapshot(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    snapshot_id: str,
) -> dict[str, Any]:
    from local_rag.design.snapshots import get_library_design_snapshot
    record = get_library_design_snapshot(project_id, snapshot_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Snapshot not found.")
    return {
        "project_id": project_id,
        "snapshot_id": record.get("snapshot_id") or snapshot_id,
        "name": record.get("name"),
        "created_at": record.get("created_at"),
        "design_version": record.get("design_version"),
        "design": record.get("design"),
    }


@router.post("/libraries/{project_id}/design/compile")
async def post_compile_library_design(
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
) -> dict[str, Any]:
    design = builder_call("load_library_design", project_id, create_if_missing=True)
    platform = builder_call("_platform_for_library", project_id)
    from local_rag.org.storage import resolve_project_org_context
    oid, _ = resolve_project_org_context(project_id)
    manifest, issues = builder_call("compile_library", design, platform=platform, org_id=oid)
    return {
        "project_id": manifest.project_id,
        "issues": [
            {"code": i.code, "severity": i.severity, "message": i.message}
            for i in issues
        ],
    }


@router.post("/libraries/{project_id}/apply", responses=merge_responses(RESPONSE_400, RESPONSE_404))
async def post_apply_library(
    project_id: Annotated[str, Depends(require_project_admin_in_org)],
) -> dict[str, Any]:
    manifest = builder_call("load_manifest", project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found. Save and compile first.")
    issues = builder_call("apply_project", manifest, sync_process_runtime=True)
    blocking = [i for i in issues if i.severity == "block"]
    if blocking:
        raise HTTPException(
            status_code=400,
            detail=json.dumps(
                {
                    "status": builder_call("resolve_user_status", issues),
                    "issues": [i.__dict__ for i in blocking],
                }
            ),
        )
    return {
        "applied": True,
        "project_id": project_id,
        "status": builder_call("resolve_user_status", issues),
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }

