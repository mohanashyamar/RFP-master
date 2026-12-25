"""
api/routes/builder.py
---------------------
RAG Builder — platform/library design CRUD, compile, models, credentials.

This module is the stable public facade: it owns the ``/api/builder`` router and
re-exports the collaborators and helpers that route handlers (now in
``api/routes/builder_modules/``) resolve at call time. Existing imports such as
``from api.routes.builder import router`` and patches such as
``patch("api.routes.builder.load_manifest")`` keep working unchanged.
"""

from __future__ import annotations

from fastapi import APIRouter

from api.builder_schemas import LibraryDesignBody
from api.deps.admin import require_platform_admin
from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import require_api_authenticated, require_org_admin, require_org_reader
from api.deps.org_scope import require_project_admin_in_org, require_project_reader_in_org
from api.routes.builder_catalog import router as builder_catalog_router
from api.routes.builder_modules import credential_routes, library_routes, platform_routes, prompt_routes
from api.routes.builder_modules.library_routes import _platform_for_library
from api.routes.builder_modules.prompt_routes import (
    _apply_prompt_body_to_design,
    _apply_prompt_body_to_manifest,
)
from api.routes.builder_modules.shared import (
    BLOCK_METADATA,
    PROMPT_ANSWER_SYSTEM_FILE,
    PROMPT_USER_TEMPLATE_FILE,
    CredentialBody,
    DesignSnapshotBody,
    GeneratePreviewBody,
    OrgInferenceSecretsBody,
    PlatformDesignBody,
    PromptsBody,
    _behavior_profile_id_for_library,
    _clear_project_prompt_override_files,
    _invalidate_library_prompt_cache,
    _issues_payload,
    _prepare_library_design_save,
    _prepare_platform_design_save,
    _raise_design_version_conflict,
    _require_path_org_admin,
    _require_platform_design_writer,
)
from api.services.builder_design_version import apply_design_version_for_save, design_conflict_detail
from api.services.builder_save import (
    reset_library_settings,
    reset_platform_settings,
    resolved_models_payload,
    save_library_settings,
    save_platform_settings,
)
from local_rag.compatibility import resolve_user_status
from local_rag.design.compiler import compile_all, compile_library, compile_platform
from local_rag.design.credentials import delete_credential, upsert_credential
from local_rag.design.loader import (
    load_library_design,
    load_platform_design,
    save_library_design,
    save_platform_design,
)
from local_rag.design.pipeline_generation import generation_status_payload
from local_rag.design.pipeline_topology import execution_order_payload
from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.design.validator import validate_library_design, validate_platform_design
from local_rag.design.versioning import format_design_etag, resolve_expected_version
from local_rag.generation.prompts import load_prompt_file, save_prompt_file
from local_rag.generation.template_registry import get_template_registry
from local_rag.logger import log
from local_rag.project.loader import apply_project, load_manifest

__all__ = [
    "router",
    "LibraryDesignBody",
    "require_platform_admin",
    "assert_caller_may_access_org",
    "require_api_authenticated",
    "require_org_admin",
    "require_org_reader",
    "require_project_admin_in_org",
    "require_project_reader_in_org",
    "_platform_for_library",
    "_apply_prompt_body_to_design",
    "_apply_prompt_body_to_manifest",
    "BLOCK_METADATA",
    "PROMPT_ANSWER_SYSTEM_FILE",
    "PROMPT_USER_TEMPLATE_FILE",
    "CredentialBody",
    "DesignSnapshotBody",
    "GeneratePreviewBody",
    "OrgInferenceSecretsBody",
    "PlatformDesignBody",
    "PromptsBody",
    "_behavior_profile_id_for_library",
    "_clear_project_prompt_override_files",
    "_invalidate_library_prompt_cache",
    "_issues_payload",
    "_prepare_library_design_save",
    "_prepare_platform_design_save",
    "_raise_design_version_conflict",
    "_require_path_org_admin",
    "_require_platform_design_writer",
    "apply_design_version_for_save",
    "design_conflict_detail",
    "reset_library_settings",
    "reset_platform_settings",
    "resolved_models_payload",
    "save_library_settings",
    "save_platform_settings",
    "resolve_user_status",
    "compile_all",
    "compile_library",
    "compile_platform",
    "delete_credential",
    "upsert_credential",
    "load_library_design",
    "load_platform_design",
    "save_library_design",
    "save_platform_design",
    "generation_status_payload",
    "execution_order_payload",
    "LibraryDesign",
    "PlatformDesign",
    "validate_library_design",
    "validate_platform_design",
    "format_design_etag",
    "resolve_expected_version",
    "load_prompt_file",
    "save_prompt_file",
    "get_template_registry",
    "log",
    "apply_project",
    "load_manifest",
]

router = APIRouter(prefix="/api/builder", tags=["builder"])
router.include_router(builder_catalog_router)
router.include_router(platform_routes.router)
router.include_router(library_routes.router)
router.include_router(prompt_routes.router)
router.include_router(credential_routes.router)
