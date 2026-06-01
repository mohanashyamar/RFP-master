"""Connection details payload for organization API + MCP integrators."""

from __future__ import annotations

import json
from typing import Any

from local_rag.org.mcp_snippet import (
    build_claude_desktop_mcp_snippet,
    build_org_mcp_snippet,
    mcp_gateway_url,
)
from local_rag.runtime.public_urls import resolve_api_public_url
from local_rag.org.storage import (
    org_vector_db_path_relative,
    project_collection_name,
    resolve_vector_index_for_project,
)
from local_rag.project.loader import load_manifest
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import project_ids_for_org


def _org_collections(org_id: str) -> list[dict[str, str]]:
    manifest = load_workspace()
    rows: list[dict[str, str]] = []
    for node in manifest.nodes:
        if not node.project_id:
            continue
        node_org = node.org_id
        if node_org != org_id:
            continue
        loaded = load_manifest(node.project_id)
        index = resolve_vector_index_for_project(
            node.project_id,
            loaded.index if loaded else None,
        )
        coll_name = str(index.get("collection", project_collection_name(node.project_id)))
        rows.append({
            "project_id": node.project_id,
            "scope_node_id": node.id,
            "display_name": node.display_name,
            "chroma_collection": coll_name,
        })
    return rows


def _org_root_node_id(org_id: str) -> str | None:
    manifest = load_workspace()
    for root in manifest.org_roots():
        if root.org_id == org_id:
            return root.id
    return None


def _effective_api_base(api_base: str) -> str:
    explicit = (api_base or "").strip().rstrip("/")
    if explicit and "testserver" not in explicit.lower():
        return explicit
    return resolve_api_public_url().rstrip("/")


def build_org_connection_details(org_id: str, *, api_base: str = "") -> dict[str, Any]:
    """Structured connection info for Dashboard copy panels."""
    manifest = load_workspace()
    record = manifest.organization_by_id(org_id)
    if record is None:
        raise ValueError(f"Organization not found: {org_id}")
    project_ids = project_ids_for_org(org_id)
    collections = _org_collections(org_id)
    root_node_id = _org_root_node_id(org_id)
    mcp_cursor_snippet = build_org_mcp_snippet(org_id, display_name=record.display_name)
    mcp_claude_snippet = build_claude_desktop_mcp_snippet(org_id)
    mcp_server_key = mcp_cursor_snippet["mcp_server_key"]
    mcp_claude_server_key = mcp_claude_snippet["mcp_server_key"]
    mcp_cursor_text = json.dumps(mcp_cursor_snippet, indent=2)
    mcp_claude_text = json.dumps(mcp_claude_snippet, indent=2)
    mcp_url = mcp_gateway_url()
    base = _effective_api_base(api_base)
    search_path = f"/api/organizations/{org_id}/search"
    generate_path = f"/api/organizations/{org_id}/generate"
    search_url = f"{base}{search_path}"
    curl_lines = [
        f'curl -X POST "{search_url}" \\',
        '  -H "Content-Type: application/json" \\',
        '  -d \'{"query":"your question","max_results":5}\'',
    ]
    if root_node_id:
        curl_lines[-1] = (
            '  -d \'{"query":"your question","max_results":5,'
            f'"scope_node_id":"{root_node_id}"}}\''
        )
    curl_example = "\n".join(curl_lines)
    tool_example = (
        f'search_org_knowledge(org_id="{org_id}", query="your question", max_results=5)'
    )
    generate_example = (
        f'generate_org_answer(org_id="{org_id}", question="your question", max_results=5)'
    )
    chroma_collections = [c.get("chroma_collection", "") for c in collections if c.get("chroma_collection")]
    if len(chroma_collections) == 1:
        chroma_summary = chroma_collections[0]
    elif chroma_collections:
        chroma_summary = f"(per-project, {len(chroma_collections)} collections)"
    else:
        chroma_summary = "(no collections)"
    return {
        "org_id": org_id,
        "display_name": record.display_name,
        "chroma_collection": chroma_summary,
        "chroma_collections": chroma_collections,
        "vector_db_path": org_vector_db_path_relative(org_id),
        "project_ids": project_ids,
        "collections": collections,
        "org_root_scope_node_id": root_node_id,
        "mcp_url": mcp_url,
        "mcp_server_key": mcp_server_key,
        "mcp_claude_server_key": mcp_claude_server_key,
        "mcp_tool_example": tool_example,
        "mcp_generate_example": generate_example,
        "api": {
            "search": search_path,
            "generate": generate_path,
            "query": f"/api/organizations/{org_id}/query",
            "runtime_status": f"/api/organizations/{org_id}/runtime-status",
            "projects": f"/api/organizations/{org_id}/projects",
        },
        "curl_example": curl_example,
        "mcp_snippet": mcp_cursor_snippet,
        "mcp_snippet_text": mcp_cursor_text,
        "mcp_cursor_snippet": mcp_cursor_snippet,
        "mcp_cursor_snippet_text": mcp_cursor_text,
        "mcp_claude_snippet": mcp_claude_snippet,
        "mcp_claude_snippet_text": mcp_claude_text,
    }
