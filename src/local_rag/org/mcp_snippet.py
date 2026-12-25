"""HTTP MCP config snippets for organization-scoped SmartD gateway."""

from __future__ import annotations

from local_rag.branding import app_display_name

from typing import Any

from local_rag.workspace.loader import load_workspace

MCP_SERVER_KEY = "smartd-org-kb"
def _brand_prefix() -> str:
    return f"{app_display_name()} — "
_MCP_REMOTE_PKG = "mcp-remote@0.1.17"


def mcp_gateway_url() -> str:
    from local_rag.runtime.public_urls import resolve_mcp_public_url

    return resolve_mcp_public_url()


def claude_desktop_server_key(org_id: str) -> str:
    """Stable Claude Desktop mcpServers key (alphanumeric + hyphen only)."""
    return f"smartd-{org_id}"


def mcp_server_display_key(display_name: str, org_id: str) -> str:
    """Human-readable Cursor mcpServers key; suffix org_id when names collide."""
    name = (display_name or org_id).strip() or org_id
    base = f"{_brand_prefix()}{name}"
    manifest = load_workspace(create_if_missing=False)
    if manifest is None:
        return base
    same_name = [
        o.id
        for o in manifest.organizations
        if (o.display_name or o.id).strip() == name
    ]
    if len(same_name) > 1:
        return f"{base} ({org_id})"
    return base


def _server_block(org_id: str, *, api_key_placeholder: str) -> dict[str, Any]:
    return {
        "url": mcp_gateway_url(),
        "headers": {
            "X-API-Key": api_key_placeholder,
            "X-Org-Id": org_id,
        },
    }


def _claude_desktop_server_block(
    org_id: str,
    *,
    api_key_env_var: str = "SMARTD_API_KEY",
) -> dict[str, Any]:
    """stdio mcp-remote bridge for Claude Desktop (url-only configs are rejected)."""
    return {
        "command": "npx",
        "args": [
            "-y",
            _MCP_REMOTE_PKG,
            mcp_gateway_url(),
            "--allow-http",
            "--header",
            f"X-Org-Id:{org_id}",
            "--header",
            f"X-API-Key:${{{api_key_env_var}}}",
        ],
        "env": {
            api_key_env_var: "",
        },
    }


def build_claude_desktop_mcp_snippet(
    org_id: str,
    *,
    api_key_env_var: str = "SMARTD_API_KEY",
) -> dict[str, Any]:
    """Claude Desktop mcpServers block (stdio via mcp-remote)."""
    server_key = claude_desktop_server_key(org_id)
    return {
        "org_id": org_id,
        "mcp_server_key": server_key,
        "mcpServers": {
            server_key: _claude_desktop_server_block(
                org_id,
                api_key_env_var=api_key_env_var,
            ),
        },
    }


def build_org_mcp_snippet(
    org_id: str,
    *,
    display_name: str | None = None,
    api_key_placeholder: str = "<SMARTD_API_KEY>",
) -> dict[str, Any]:
    """Cursor mcpServers block for one organization (default org via X-Org-Id)."""
    manifest = load_workspace(create_if_missing=False)
    record = manifest.organization_by_id(org_id) if manifest else None
    label = display_name or (record.display_name if record else org_id)
    server_key = mcp_server_display_key(label, org_id)
    return {
        "org_id": org_id,
        "mcp_server_key": server_key,
        "mcpServers": {
            server_key: _server_block(org_id, api_key_placeholder=api_key_placeholder),
        },
    }


def build_cursor_mcp_config(
    *,
    api_key_placeholder: str = "<SMARTD_API_KEY>",
    allowed_org_ids: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Full Cursor mcpServers object — one entry per workspace organization."""
    manifest = load_workspace(create_if_missing=False)
    servers: dict[str, Any] = {}
    if manifest is None:
        return {"mcpServers": servers}
    used_keys: dict[str, str] = {}
    for record in manifest.organizations:
        if allowed_org_ids is not None and record.id not in allowed_org_ids:
            continue
        key = mcp_server_display_key(record.display_name, record.id)
        if key in used_keys and used_keys[key] != record.id:
            key = f"{_brand_prefix()}{record.display_name} ({record.id})"
        used_keys[key] = record.id
        servers[key] = _server_block(record.id, api_key_placeholder=api_key_placeholder)
    return {"mcpServers": servers}
