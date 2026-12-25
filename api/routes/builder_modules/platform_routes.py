"""Builder platform routes: block palette, templates, platform design, deprecated secrets."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from api.deps.admin import require_platform_admin
from api.deps.org_role import require_api_authenticated, require_org_reader
from api.deps.api_key_scope import assert_caller_may_access_org
from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_403, RESPONSE_404, RESPONSE_409, RESPONSE_422, merge_responses
from api.routes.builder_modules.compat import builder_call
from api.routes.builder_modules.shared import (
    BLOCK_METADATA,
    OrgInferenceSecretsBody,
    PlatformDesignBody,
    _require_path_org_admin,
)
from local_rag.design.schema import PlatformDesign
from local_rag.design.versioning import format_design_etag
from local_rag.logger import log

router = APIRouter()

@router.get("/blocks")
async def get_blocks(
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    return {"blocks": BLOCK_METADATA}


@router.get("/pipeline/field-schema")
async def get_pipeline_field_schema(
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    from local_rag.design.pipeline_field_schema import list_pipeline_field_schema

    return list_pipeline_field_schema()


@router.get("/blocks/{block_type}/schema", responses=RESPONSE_404)
async def get_block_type_schema(
    block_type: str,
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    from local_rag.design.pipeline_field_schema import fields_for_block

    fields = fields_for_block(block_type)
    if not fields:
        raise HTTPException(status_code=404, detail=f"No schema for block type: {block_type}")
    return {"block_type": block_type, "fields": fields}


@router.get("/templates")
async def get_templates(
    _: Annotated[None, Depends(require_api_authenticated)],
) -> dict[str, Any]:
    from local_rag.design.templates import list_templates
    return {"templates": list_templates()}


@router.post("/templates/{template_id}/apply", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def apply_template(
    template_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    from local_rag.design.templates import get_template
    from local_rag.design.loader import save_platform_design
    from local_rag.design.schema import PlatformDesign

    tpl = get_template(template_id)
    if tpl is None:
        raise HTTPException(status_code=404, detail="Template not found")
    design = PlatformDesign.from_dict(tpl["platform_design"])
    builder_call("save_platform_design", design)
    return builder_call("compile_all", design)


@router.get("/platform/design")
async def get_platform_design(
    response: Response,
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    oid = (org_id or "").strip()
    if oid:
        require_org_reader(oid)
        assert_caller_may_access_org(oid)
    else:
        require_platform_admin()
    design = builder_call("load_platform_design", org_id=org_id)
    response.headers["ETag"] = format_design_etag(design.design_version)
    issues = builder_call("validate_platform_design", design)
    return {
        "design": design.to_dict(),
        "design_version": design.design_version,
        "issues": [{"code": i.code, "severity": i.severity, "message": i.message} for i in issues],
    }


@router.put("/platform/design", responses=merge_responses(RESPONSE_403, RESPONSE_409, RESPONSE_422))
async def put_platform_design(
    body: PlatformDesignBody,
    compile_after: Annotated[bool, Query(alias="compile")] = True,
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
    force: Annotated[bool, Query(description="Overwrite server design without version check")] = False,
) -> dict[str, Any]:
    builder_call("_require_platform_design_writer", org_id)
    incoming = PlatformDesign.from_dict(body.design)
    design = builder_call("_prepare_platform_design_save", org_id, incoming, if_match=if_match, force=force)
    issues = builder_call("validate_platform_design", design)
    if any(i.severity == "block" for i in issues):
        builder_call("save_platform_design", design, org_id=org_id)
        raise HTTPException(
            status_code=422,
            detail={
                "code": ErrorCode.VALIDATION_ERROR.value,
                "detail": "Platform design has blocking validation issues.",
                "issues": builder_call("_issues_payload", issues),
                "saved": True,
                "applied": False,
                "status": "blocked",
                "design_version": design.design_version,
            },
        )
    try:
        if compile_after:
            result = builder_call("save_platform_settings", design, org_id=org_id)
            result["design_version"] = design.design_version
            return result
        builder_call("save_platform_design", design, org_id=org_id)
        return {
            "saved": True,
            "applied": False,
            "issues": builder_call("_issues_payload", issues),
            "post_save_hint": "ready",
            "design_version": design.design_version,
        }
    except ValueError as exc:
        log.warning("Platform design save failed validation: %s", exc)
        raise HTTPException(
            status_code=422,
            detail=problem_detail(code=ErrorCode.VALIDATION_ERROR, detail=str(exc)),
        ) from exc
    except Exception as exc:
        log.error("Platform design save failed: %s", exc, exc_info=True)
        raise HTTPException(
            status_code=422,
            detail=problem_detail(
                code=ErrorCode.REQUEST_INVALID,
                detail="Platform design could not be compiled. Check model and structure settings.",
            ),
        ) from exc


@router.post("/platform/design/reset", responses=merge_responses(RESPONSE_403, RESPONSE_422))
async def post_reset_platform_design(
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    builder_call("_require_platform_design_writer", org_id)
    try:
        return builder_call("reset_platform_settings", org_id=org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=problem_detail(code=ErrorCode.VALIDATION_ERROR, detail=str(exc)),
        ) from exc


@router.post("/platform/design/compile", responses=merge_responses(RESPONSE_403, RESPONSE_422))
async def post_compile_platform(
    org_id: Annotated[str | None, Query(description="Organization id for platform design")] = None,
) -> dict[str, Any]:
    builder_call("_require_platform_design_writer", org_id)
    design = builder_call("load_platform_design", org_id=org_id)
    issues = builder_call("validate_platform_design", design)
    if any(i.severity == "block" for i in issues):
        return {
            "issues": builder_call("_issues_payload", issues),
            "status": "blocked",
        }
    try:
        return builder_call("compile_all", design, org_id=org_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=problem_detail(code=ErrorCode.VALIDATION_ERROR, detail=str(exc)),
        ) from exc


@router.get(
    "/orgs/{org_id}/inference-secrets",
    responses=RESPONSE_403,
    deprecated=True,
)
async def get_org_inference_secrets(
    org_id: Annotated[str, Depends(_require_path_org_admin)],
) -> dict[str, bool]:
    raise HTTPException(
        status_code=410,
        detail=problem_detail(
            code=ErrorCode.VALIDATION_ERROR,
            detail=(
                "Inference secrets API removed. Connect cloud models via "
                "POST /api/organizations/{org_id}/models/connect "
                "(Platform → Organization defaults → Cloud inference models)."
            ),
        ),
    )


@router.put(
    "/orgs/{org_id}/inference-secrets",
    responses=RESPONSE_403,
    deprecated=True,
)
async def put_org_inference_secrets(
    org_id: Annotated[str, Depends(_require_path_org_admin)],
    body: OrgInferenceSecretsBody,
) -> dict[str, bool]:
    raise HTTPException(
        status_code=410,
        detail=problem_detail(
            code=ErrorCode.VALIDATION_ERROR,
            detail=(
                "Inference secrets API removed. Connect cloud models via "
                "POST /api/organizations/{org_id}/models/connect "
                "(Platform → Organization defaults → Cloud inference models)."
            ),
        ),
    )

