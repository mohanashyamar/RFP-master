"""MCP gateway platform prompts and context profile resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.formatting.profiles import DEFAULT_CONTEXT_PROFILE, PROPOSALS_CONTEXT_PROFILE
from services.mcp_gateway.context_profile import resolve_mcp_context_profile


def test_gateway_prompt_files_exist() -> None:
    gateway = Path(__file__).resolve().parents[1] / "services" / "mcp_gateway"
    instructions = (gateway / "prompts" / "mcp_instructions.md").read_text(encoding="utf-8")
    enforcement = (gateway / "prompts" / "mcp_tool_enforcement.md").read_text(encoding="utf-8")
    assert "search_org_knowledge" in instructions
    assert "RFP" not in instructions
    assert "MCP ENFORCEMENT" in enforcement
    assert "RFP" not in enforcement


def test_server_loads_gateway_prompts_not_rfp_app() -> None:
    from services.mcp_gateway import server

    server._tool_enforcement_cache = None
    text = server._load_tool_enforcement()
    assert "MCP ENFORCEMENT" in text
    assert "apps/rfp" not in str(server._TOOL_ENFORCEMENT_PATH)
    instructions = server._load_instructions()
    assert "search_org_knowledge" in instructions
    assert "RFP" not in instructions


def test_resolve_mcp_context_profile_defaults_for_multi_project() -> None:
    assert resolve_mcp_context_profile([]) == DEFAULT_CONTEXT_PROFILE
    assert resolve_mcp_context_profile(["a", "b"]) == DEFAULT_CONTEXT_PROFILE


def test_resolve_mcp_context_profile_from_single_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    projects = tmp_path / "projects"
    lib = projects / "lib-a"
    lib.mkdir(parents=True)
    (lib / "kb.project.yaml").write_text(
        "generation:\n  context_profile: proposals\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    assert resolve_mcp_context_profile(["lib-a"]) == PROPOSALS_CONTEXT_PROFILE
