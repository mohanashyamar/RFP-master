"""MCP tools for organization AI prompt configuration."""

from __future__ import annotations

import threading
from typing import Any

from api.services import org_prompt_config_service as prompt_svc
from services.mcp_gateway.rbac import assert_mcp_org_reader, assert_mcp_org_settings_admin
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _opt_str(raw: str) -> str | None:
    return raw if (raw or "").strip() else None


def _get_org_prompt_config_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_reader(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = prompt_svc.get_org_prompt_config_payload(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_get_org_prompt_config", oid)
    return format_json(payload)


def _set_org_prompt_config_impl(
    startup_done: threading.Event,
    org_id: str = "",
    answer_system: str = "",
    user_template: str = "",
    mcp_instructions: str = "",
    rerank_instruction: str = "",
    context_profile: str = "",
    reset_to_platform_defaults: bool = False,
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_settings_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = prompt_svc.patch_org_prompt_config(
            oid,
            answer_system=_opt_str(answer_system),
            user_template=_opt_str(user_template),
            mcp_instructions=_opt_str(mcp_instructions),
            rerank_instruction=_opt_str(rerank_instruction),
            context_profile=_opt_str(context_profile),
            reset_to_platform_defaults=reset_to_platform_defaults,
        )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_set_org_prompt_config", oid, reset=reset_to_platform_defaults)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_org_prompt_config(org_id: str = "") -> str:
        """Get effective AI prompt configuration for an organization."""
        return _get_org_prompt_config_impl(startup_done, org_id)

    @mcp.tool()
    def set_org_prompt_config(
        org_id: str = "",
        answer_system: str = "",
        user_template: str = "",
        mcp_instructions: str = "",
        rerank_instruction: str = "",
        context_profile: str = "",
        reset_to_platform_defaults: bool = False,
    ) -> str:
        """Patch org prompt overrides (settings admin). Empty strings leave fields unchanged."""
        return _set_org_prompt_config_impl(
            startup_done,
            org_id,
            answer_system,
            user_template,
            mcp_instructions,
            rerank_instruction,
            context_profile,
            reset_to_platform_defaults,
        )
