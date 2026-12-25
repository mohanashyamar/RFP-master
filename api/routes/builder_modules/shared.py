"""Shared metadata, request bodies, and helpers for the builder routes."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field

from api.errors import ErrorCode
from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import require_org_admin
from api.routes.builder_modules.compat import builder_call
from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.design.versioning import resolve_expected_version
from api.services.builder_design_version import apply_design_version_for_save, design_conflict_detail

PROMPT_ANSWER_SYSTEM_FILE = "answer_system.md"
PROMPT_USER_TEMPLATE_FILE = "user_template.md"


def _clear_project_prompt_override_files(project_id: str) -> None:
    from local_rag.generation.prompts import project_prompts_dir

    directory = project_prompts_dir(project_id)
    for name in (PROMPT_ANSWER_SYSTEM_FILE, PROMPT_USER_TEMPLATE_FILE):
        path = directory / name
        if path.is_file():
            path.unlink()


def _invalidate_library_prompt_cache(project_id: str) -> None:
    from local_rag.prompt.config_cache import invalidate_prompt_config_cache

    try:
        from local_rag.org.storage import require_project_org_id

        oid = require_project_org_id(project_id)
        invalidate_prompt_config_cache(org_id=oid, project_id=project_id)
    except Exception:
        invalidate_prompt_config_cache(project_id=project_id)


def _behavior_profile_id_for_library(project_id: str, manifest: Any | None) -> str:
    if manifest is not None:
        value = str((manifest.generation or {}).get("behavior_profile_id", "") or "").strip()
        if value:
            return value
    design = builder_call("load_library_design", project_id, create_if_missing=False)
    if design is None:
        return ""
    generator = dict((design.blocks or {}).get("generator") or {})
    return str(generator.get("behavior_profile_id", "") or "").strip()

BLOCK_METADATA = [
    {
        "id": "vector_store",
        "label": "Search database",
        "palette": "platform",
        "description": "Where vectors and keyword indexes are stored.",
    },
    {
        "id": "structure",
        "label": "Organization structure",
        "palette": "platform",
        "description": "Divisions, teams, and document libraries.",
    },
    {
        "id": "embedding_default",
        "label": "Indexing model",
        "palette": "platform",
        "description": "Default embedding model for new libraries.",
    },
    {
        "id": "rerank_default",
        "label": "Reranking model",
        "palette": "platform",
        "description": "Default reranker for search results.",
    },
    {
        "id": "credentials",
        "label": "API credentials",
        "palette": "platform",
        "description": "Keys for online model providers.",
    },
    {
        "id": "ingest",
        "label": "Sources",
        "palette": "library",
        "description": "Upload and folder sync.",
    },
    {
        "id": "chunk",
        "label": "Chunking",
        "palette": "library",
        "description": "Passage size and PDF handling.",
    },
    {
        "id": "retrieve",
        "label": "Search",
        "palette": "library",
        "description": "Hybrid retrieval, query expansion, and filters.",
    },
    {
        "id": "generator",
        "label": "Generator",
        "palette": "library",
        "description": "LLM answer synthesis, prompts, and model settings.",
    },
    {
        "id": "connect",
        "label": "Connect",
        "palette": "library",
        "description": "MCP and export for assistants.",
    },
]


class PlatformDesignBody(BaseModel):
    design: dict[str, Any]


class DesignSnapshotBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)


class CredentialBody(BaseModel):
    label: str = Field(..., min_length=1)
    provider: str = Field(..., min_length=1)
    api_key: str = Field(..., min_length=1)
    base_url: str | None = None
    credential_id: str | None = None


class PromptsBody(BaseModel):
    answer_system: str = ""
    user_template: str = "{{context}}\n\nQuestion: {{question}}"
    mcp_instructions: str = ""
    behavior_profile_id: str | None = None
    clear_prompt_overrides: bool = False


class GeneratePreviewBody(BaseModel):
    question: str = Field(..., min_length=1)
    max_results: int = Field(default=5, ge=1, le=20)


class OrgInferenceSecretsBody(BaseModel):
    jina_api_key: str | None = None
    cohere_api_key: str | None = None


def _require_path_org_admin(org_id: str) -> str:
    oid = (org_id or "").strip()
    if not oid:
        raise HTTPException(status_code=400, detail="Organization id is required.")
    assert_caller_may_access_org(oid)
    require_org_admin(oid)
    return oid


def _require_platform_design_writer(org_id: str | None) -> None:
    oid = (org_id or "").strip()
    if oid:
        builder_call("_require_path_org_admin", oid)
        return
    builder_call("require_platform_admin")


def _issues_payload(issues: list) -> list[dict[str, str]]:
    return [
        {
            "code": i.code,
            "severity": i.severity,
            "message": i.message,
            "remediation": i.remediation,
        }
        for i in issues
    ]


def _raise_design_version_conflict(
    stored: LibraryDesign | PlatformDesign,
    *,
    if_match: str | None,
    incoming: LibraryDesign | PlatformDesign,
) -> None:
    expected = resolve_expected_version(
        if_match=if_match,
        body_version=int(incoming.design_version),
    )
    raise HTTPException(
        status_code=409,
        detail={
            "code": ErrorCode.CONFLICT.value,
            "detail": "Design was modified in another session. Reload or overwrite.",
            **design_conflict_detail(stored, expected),
        },
    )


def _prepare_platform_design_save(
    org_id: str | None,
    incoming: PlatformDesign,
    *,
    if_match: str | None,
    force: bool,
) -> PlatformDesign:
    stored = builder_call("load_platform_design", org_id=org_id)
    try:
        return apply_design_version_for_save(stored, incoming, if_match=if_match, force=force)
    except ValueError:
        _raise_design_version_conflict(stored, if_match=if_match, incoming=incoming)
    return incoming


def _prepare_library_design_save(
    project_id: str,
    incoming: LibraryDesign,
    *,
    if_match: str | None,
    force: bool,
) -> LibraryDesign:
    stored = builder_call("load_library_design", project_id, create_if_missing=True)
    incoming.project_id = project_id
    try:
        return apply_design_version_for_save(stored, incoming, if_match=if_match, force=force)
    except ValueError:
        _raise_design_version_conflict(stored, if_match=if_match, incoming=incoming)
    return incoming

