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


def _personal_mcp_key_details(
    org_id: str,
    user_id: str,
) -> tuple[str, str | None, int | None, str | None]:
    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.personal_api_keys import get_or_create_active_personal_key

    api_key_placeholder = "<SMARTD_API_KEY>"
    personal_mcp_key_note: str | None = None
    personal_mcp_key_id: int | None = None
    personal_mcp_key_secret: str | None = None
    if not is_postgres_store_enabled():
        return api_key_placeholder, personal_mcp_key_note, personal_mcp_key_id, personal_mcp_key_secret
    from local_rag.security.request_principal import get_request_principal
    from local_rag.security.trial_access import is_trial_email

    principal = get_request_principal()
    if principal is not None and is_trial_email(principal.email):
        personal_mcp_key_note = (
            "Demo sessions can review connection details. "
            "Creating a personal MCP key needs a full account."
        )
        return api_key_placeholder, personal_mcp_key_note, personal_mcp_key_id, personal_mcp_key_secret
    key_id, secret, created = get_or_create_active_personal_key(org_id, user_id=user_id)
    personal_mcp_key_id = key_id
    if created and secret:
        invalidate_api_key_cache()
        api_key_placeholder = secret
        personal_mcp_key_secret = secret
        personal_mcp_key_note = (
            "Personal MCP API key created. Copy the snippets now — the secret is shown once."
        )
    else:
        personal_mcp_key_note = (
            "Using your existing personal MCP key. Create or rotate keys under My MCP keys."
        )
    return api_key_placeholder, personal_mcp_key_note, personal_mcp_key_id, personal_mcp_key_secret


def _chroma_collection_summary(collections: list[dict[str, str]]) -> str:
    chroma_collections = [c.get("chroma_collection", "") for c in collections if c.get("chroma_collection")]
    if len(chroma_collections) == 1:
        return chroma_collections[0]
    if chroma_collections:
        return f"(per-project, {len(chroma_collections)} collections)"
    return "(no collections)"


def build_org_connection_details(
    org_id: str,
    *,
    api_base: str = "",
    user_id: str | None = None,
) -> dict[str, Any]:
    """Structured connection info for Dashboard copy panels."""
    manifest = load_workspace()
    record = manifest.organization_by_id(org_id)
    if record is None:
        raise ValueError(f"Organization not found: {org_id}")
    project_ids = project_ids_for_org(org_id)
    collections = _org_collections(org_id)
    root_node_id = _org_root_node_id(org_id)
    api_key_placeholder = "<SMARTD_API_KEY>"
    personal_mcp_key_note: str | None = None
    personal_mcp_key_id: int | None = None
    personal_mcp_key_secret: str | None = None
    uid = (user_id or "").strip()
    if uid:
        (
            api_key_placeholder,
            personal_mcp_key_note,
            personal_mcp_key_id,
            personal_mcp_key_secret,
        ) = _personal_mcp_key_details(org_id, uid)
    mcp_cursor_snippet = build_org_mcp_snippet(
        org_id,
        display_name=record.display_name,
        api_key_placeholder=api_key_placeholder,
    )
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
        f'search_org_knowledge(org_id="{org_id}", query="your question", max_results=15)'
    )
    multi_search_example = (
        f'search_org_knowledge(org_id="{org_id}", query="alternate phrasing", max_results=15)'
    )
    chroma_summary = _chroma_collection_summary(collections)
    chroma_collections = [c.get("chroma_collection", "") for c in collections if c.get("chroma_collection")]
    payload: dict[str, Any] = {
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
        "mcp_generate_example": multi_search_example,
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
    if personal_mcp_key_note:
        payload["personal_mcp_key_note"] = personal_mcp_key_note
    if personal_mcp_key_id is not None:
        payload["personal_mcp_key_id"] = personal_mcp_key_id
    if personal_mcp_key_secret:
        payload["personal_mcp_key_secret"] = personal_mcp_key_secret
    return payload
