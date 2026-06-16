"""Canonical platform defaults for generation and MCP prompts."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

DEFAULT_USER_TEMPLATE = "{{context}}\n\nQuestion: {{question}}"
DEFAULT_CONTEXT_PROFILE = "default"

_GATEWAY_PROMPTS = Path(__file__).resolve().parents[3] / "services" / "mcp_gateway" / "prompts"
_MCP_INSTRUCTIONS_PATH = _GATEWAY_PROMPTS / "mcp_instructions.md"
_MCP_ENFORCEMENT_PATH = _GATEWAY_PROMPTS / "mcp_tool_enforcement.md"


def _read_markdown(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").strip()


@lru_cache(maxsize=1)
def platform_mcp_instructions() -> str:
    return _read_markdown(_MCP_INSTRUCTIONS_PATH)


@lru_cache(maxsize=1)
def platform_mcp_tool_enforcement() -> str:
    return _read_markdown(_MCP_ENFORCEMENT_PATH)


@lru_cache(maxsize=1)
def platform_default_answer_system() -> str:
    from local_rag.generation.template_registry import get_template_registry

    general = get_template_registry().get("general-qa")
    if general is None or not general.answer_system.strip():
        raise RuntimeError(
            "Required template 'general-qa' not found. Ensure templates/general-qa.yaml is present."
        )
    return general.answer_system.strip()
