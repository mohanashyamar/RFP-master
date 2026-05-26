"""Compile platform + library designs into workspace.yaml and kb.project.yaml."""

from __future__ import annotations

from typing import Any

from local_rag.compatibility import validate_project
from local_rag.compatibility.catalog import get_model_spec
from local_rag.compatibility.types import CompatibilityIssue
from local_rag.design.loader import default_library_design, load_library_design
from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.design.validator import validate_library_design, validate_platform_design
from local_rag.index.embedding_functions import resolve_local_embedding_family
from local_rag.project.loader import load_manifest, save_manifest
from local_rag.project.manifest import ProjectManifest, new_project_manifest
from local_rag.design.loader import load_platform_design
from local_rag.org.storage import (
    org_index_block,
    resolve_project_org_context,
    resolve_vector_index_for_project,
)
from local_rag.workspace.loader import load_workspace, save_workspace
from local_rag.workspace.org import node_org_id
from local_rag.workspace.migrate import DEFAULT_ORG_ID
from local_rag.workspace.schema import (
    STRUCTURE_SCHEMA_VERSION,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
)


_VARIANT_MODES = frozenset({"minimal", "smart", "full", "hyde"})
_RETRIEVAL_MODES = frozenset({"hybrid", "vector", "bm25"})


def _resolve_retrieval_mode(retrieve_block: dict[str, Any] | None) -> str:
    if not retrieve_block:
        return "hybrid"
    raw_mode = str(retrieve_block.get("mode", "")).strip().lower()
    if raw_mode in _RETRIEVAL_MODES:
        return raw_mode
    if retrieve_block.get("hybrid") is False:
        return "vector"
    return "hybrid"


def _model_block_to_slice(
    embed_block: dict[str, Any],
    rerank_block: dict[str, Any],
    chunk_block: dict[str, Any] | None,
    retrieve_block: dict[str, Any] | None = None,
) -> dict[str, Any]:
    embed_id = str(embed_block.get("model_id", "BAAI/bge-small-en-v1.5"))
    rerank_id = str(rerank_block.get("model_id", "BAAI/bge-reranker-base"))
    embed_spec = get_model_spec(embed_id)
    chunk_tokens = 512
    overlap_tokens = 64
    tabular: dict[str, Any] = {"mode": "tabular", "anchor_column": None, "anchor_column_index": 0}
    if chunk_block:
        chunk_tokens = int(chunk_block.get("chunk_tokens", 512))
        overlap_tokens = int(chunk_block.get("overlap_tokens", 64))
        raw_anchor = chunk_block.get("anchor_column")
        if raw_anchor is not None:
            anchor_name = str(raw_anchor).strip()
            tabular["anchor_column"] = anchor_name or None
        if chunk_block.get("anchor_column_index") is not None:
            tabular["anchor_column_index"] = int(chunk_block["anchor_column_index"])
    variant_mode = "smart"
    retrieval_mode = _resolve_retrieval_mode(retrieve_block)
    confidence_threshold = None
    top_k = None
    if retrieve_block:
        raw_mode = str(retrieve_block.get("variant_mode", "smart")).strip().lower()
        if raw_mode in _VARIANT_MODES:
            variant_mode = raw_mode
        if retrieve_block.get("confidence_threshold") is not None:
            confidence_threshold = float(retrieve_block["confidence_threshold"])
        if retrieve_block.get("top_k") is not None:
            top_k = int(retrieve_block["top_k"])
    retrieval: dict[str, Any] = {
        "mode": retrieval_mode,
        "profile": "balanced",
        "variant_mode": variant_mode,
        "rerank": {
            "provider": "local" if rerank_block.get("source") != "provider" else "cloud",
            "model": rerank_id,
        },
    }
    if confidence_threshold is not None:
        retrieval["confidence_threshold"] = confidence_threshold
    if top_k is not None:
        retrieval["top_k"] = top_k
    return {
        "search_stack": "balanced",
        "embedding": {
            "provider": "local" if embed_block.get("source") != "provider" else "cloud",
            "model": embed_id,
            "family": resolve_local_embedding_family(embed_id),
            "tier": embed_spec.tier if embed_spec else "unknown",
        },
        "retrieval": retrieval,
        "chunking": {
            "prose": {
                "chunk_tokens": chunk_tokens,
                "overlap_tokens": overlap_tokens,
                "min_chars": 40,
            },
            "tabular": tabular,
        },
    }


def _structure_nodes_from_block(struct_block: dict[str, Any]) -> tuple[list[StructureNode], dict[str, Any]]:
    schema = {
        "node_types": list(struct_block.get("node_types") or []),
        "library_types": list(struct_block.get("library_types") or ["library"]),
        "root_type": struct_block.get("root_type"),
    }
    nodes: list[StructureNode] = []
    for raw in struct_block.get("nodes") or []:
        if isinstance(raw, dict):
            nodes.append(StructureNode.from_dict(raw))
    return nodes, schema


def _generator_to_manifest(gen_block: dict[str, Any]) -> dict[str, Any]:
    prompts = gen_block.get("prompts") or {}
    if not isinstance(prompts, dict):
        prompts = {}
    return {
        "enabled": bool(gen_block.get("enabled", False)),
        "credential_ref": gen_block.get("credential_ref") or None,
        "provider": str(gen_block.get("provider", "") or ""),
        "model": str(gen_block.get("model", "") or ""),
        "temperature": float(gen_block.get("temperature", 0.2)),
        "max_output_tokens": int(gen_block.get("max_output_tokens", 4096)),
        "context_profile": str(gen_block.get("context_profile", "rfp") or "rfp"),
        "prompts": {
            "answer_system": str(prompts.get("answer_system", "") or ""),
            "user_template": str(
                prompts.get("user_template", "{{context}}\n\nQuestion: {{question}}")
            ),
        },
    }


def _vector_store_index_block(
    vs_block: dict[str, Any],
    project_id: str,
    *,
    org_id: str | None = None,
) -> dict[str, Any]:
    provider = str(vs_block.get("provider", "chroma")).lower()
    template = str(vs_block.get("path_template", "projects/_workspace/orgs/{org_id}/vector_db"))
    if org_id and "{org_id}" in template:
        return org_index_block(org_id, provider=provider)
    if "{org_id}" in template and org_id:
        path = template.replace("{org_id}", org_id)
        return {
            "backend": provider,
            "path": path,
            "collection": f"{org_id.replace('-', '_')}_kb",
        }
    if "{project_id}" in template:
        path = template.replace("{project_id}", project_id)
        return {
            "backend": provider,
            "path": path,
            "collection": f"{project_id.replace('-', '_')}_kb",
        }
    return resolve_vector_index_for_project(project_id, {"backend": provider})


def _resolve_compile_org_id(
    ws: WorkspaceManifest,
    new_nodes: list[StructureNode],
    org_id: str | None,
) -> str | None:
    if org_id:
        return org_id
    for node in new_nodes:
        if node.org_id:
            return node.org_id
    if ws.organizations:
        return ws.organizations[0].id
    return None


def compile_platform(
    design: PlatformDesign,
    *,
    org_id: str | None = None,
) -> tuple[WorkspaceManifest, list[CompatibilityIssue]]:
    issues = validate_platform_design(design)
    if any(i.severity == "block" for i in issues):
        return load_workspace(create_if_missing=False), issues
    blocks = design.blocks
    struct_block = blocks.get("structure") or {}
    new_nodes, structure_schema = _structure_nodes_from_block(struct_block)
    ws = load_workspace(create_if_missing=True)
    oid = _resolve_compile_org_id(ws, new_nodes, org_id) or DEFAULT_ORG_ID
    if ws.organization_by_id(oid) is None:
        root_name = "My Organization"
        root = next((n for n in new_nodes if n.parent_id is None), None)
        if root:
            root_name = root.display_name
        ws.organizations.append(
            OrganizationRecord(id=oid, display_name=root_name, storage_profile="local"),
        )
    for node in new_nodes:
        if not node.org_id:
            node.org_id = oid
    kept_nodes: list[StructureNode] = []
    for node in ws.nodes:
        resolved = node.org_id or node_org_id(node, ws)
        if resolved != oid:
            kept_nodes.append(node)
    ws.nodes = kept_nodes + new_nodes
    if structure_schema:
        ws.structure_schema = structure_schema
    root = next((n for n in new_nodes if n.parent_id is None), None)
    if root:
        record = ws.organization_by_id(oid)
        if record is not None:
            record.display_name = root.display_name
    ws.schema_version = STRUCTURE_SCHEMA_VERSION
    ws._sync_legacy_organization()
    save_workspace(ws)
    library_types = set((ws.structure_schema or {}).get("library_types") or ["library"])
    for node in new_nodes:
        if node.type not in library_types or not node.project_id:
            continue
        lib_design = load_library_design(node.project_id, create_if_missing=True)
        compile_library(lib_design, platform=design, workspace=ws, org_id=oid)
    return ws, issues


def _merge_library_model_blocks(
    design: LibraryDesign,
    platform: PlatformDesign,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    blocks = design.blocks
    plat_blocks = platform.blocks
    embed_block = dict(plat_blocks.get("embedding_default") or {})
    rerank_block = dict(plat_blocks.get("rerank_default") or {})
    override_embed = (design.overrides or {}).get("embedding")
    override_rerank = (design.overrides or {}).get("rerank")
    if override_embed and isinstance(override_embed, dict):
        embed_block.update(override_embed)
    if override_rerank and isinstance(override_rerank, dict):
        rerank_block.update(override_rerank)
    chunk_block = blocks.get("chunk") or {}
    retrieve_block = blocks.get("retrieve") or {}
    vs_block = plat_blocks.get("vector_store") or {}
    return embed_block, rerank_block, chunk_block, retrieve_block, vs_block


def _apply_library_blocks_to_manifest(
    manifest: ProjectManifest,
    *,
    design: LibraryDesign,
    slice_data: dict[str, Any],
    vs_block: dict[str, Any],
    chunk_block: dict[str, Any],
    ingest_block: dict[str, Any],
    gen_block: dict[str, Any],
    org_id: str | None = None,
) -> None:
    manifest.merge_stack_slice(slice_data)
    lib_org = org_id
    if lib_org is None:
        lib_org, _ = resolve_project_org_context(design.project_id)
    manifest.index = _vector_store_index_block(vs_block, design.project_id, org_id=lib_org)
    manifest.ingest = {
        **(manifest.ingest or {}),
        "enrich_metadata": bool(ingest_block.get("enrich", False)),
        "pdf_table_mode": str(chunk_block.get("pdf_table_mode", "auto")),
    }
    manifest.generation = _generator_to_manifest(gen_block if isinstance(gen_block, dict) else {})


def _apply_workspace_node_metadata(
    manifest: ProjectManifest,
    design: LibraryDesign,
    workspace: WorkspaceManifest | None,
) -> None:
    if workspace is None:
        return
    library_types = set((workspace.structure_schema or {}).get("library_types") or ["library"])
    for node in workspace.nodes:
        if node.project_id != design.project_id or node.type not in library_types:
            continue
        manifest.display_name = node.display_name
        tags = dict(node.default_tags)
        if tags:
            manifest.corpus = {**(manifest.corpus or {}), "tags": tags}
        break


def compile_library(
    design: LibraryDesign,
    *,
    platform: PlatformDesign | None = None,
    workspace: WorkspaceManifest | None = None,
    org_id: str | None = None,
) -> tuple[ProjectManifest, list[CompatibilityIssue]]:
    platform = platform or load_platform_design()
    issues = validate_library_design(design, platform)
    if any(i.severity == "block" for i in issues):
        existing = load_manifest(design.project_id)
        if existing is None:
            raise ValueError(issues[0].message)
        return existing, issues
    blocks = design.blocks
    embed_block, rerank_block, chunk_block, retrieve_block, vs_block = _merge_library_model_blocks(
        design, platform,
    )
    slice_data = _model_block_to_slice(embed_block, rerank_block, chunk_block, retrieve_block)
    manifest = load_manifest(design.project_id)
    if manifest is None:
        manifest = new_project_manifest(design.project_id, search_stack="balanced")
    _apply_library_blocks_to_manifest(
        manifest,
        design=design,
        slice_data=slice_data,
        vs_block=vs_block,
        chunk_block=chunk_block,
        ingest_block=blocks.get("ingest") or {},
        gen_block=blocks.get("generator") or {},
        org_id=org_id,
    )
    _apply_workspace_node_metadata(manifest, design, workspace)
    proj_issues = validate_project(manifest.to_dict())
    issues.extend(proj_issues)
    if not any(i.severity == "block" for i in proj_issues):
        save_manifest(manifest)
    return manifest, issues


def compile_all(
    platform: PlatformDesign | None = None,
    *,
    org_id: str | None = None,
) -> dict[str, Any]:
    """Compile platform then every library referenced in structure for one organization."""
    platform = platform or load_platform_design(org_id=org_id)
    ws, plat_issues = compile_platform(platform, org_id=org_id)
    library_types = set((ws.structure_schema or {}).get("library_types") or ["library"])
    lib_results: dict[str, Any] = {}
    all_issues = list(plat_issues)
    for node in ws.nodes:
        if node.type not in library_types or not node.project_id:
            continue
        if org_id:
            resolved = node.org_id or node_org_id(node, ws)
            if resolved != org_id:
                continue
        try:
            lib_design = load_library_design(node.project_id, create_if_missing=True)
        except FileNotFoundError:
            lib_design = default_library_design(node.project_id)
        node_org = node.org_id or node_org_id(node, ws)
        manifest, lib_issues = compile_library(
            lib_design,
            platform=platform,
            workspace=ws,
            org_id=node_org,
        )
        lib_results[node.project_id] = {"display_name": manifest.display_name}
        all_issues.extend(lib_issues)
    return {
        "workspace": ws.to_dict(),
        "libraries_compiled": list(lib_results.keys()),
        "issues": [
            {"code": i.code, "severity": i.severity, "message": i.message}
            for i in all_issues
        ],
    }
