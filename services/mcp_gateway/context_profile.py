"""Resolve generation context profile for MCP retrieval formatting."""

from __future__ import annotations

from local_rag.formatting.profiles import DEFAULT_CONTEXT_PROFILE, KNOWN_PROFILE_IDS
from local_rag.generation.config import generation_from_manifest
from local_rag.project.loader import load_manifest


def resolve_mcp_context_profile(project_ids: list[str]) -> str:
    """Use a single library's manifest profile; otherwise platform default."""
    if len(project_ids) != 1:
        return DEFAULT_CONTEXT_PROFILE
    manifest = load_manifest(project_ids[0])
    if manifest is None:
        return DEFAULT_CONTEXT_PROFILE
    raw = manifest.to_dict() if hasattr(manifest, "to_dict") else {}
    profile = generation_from_manifest(raw).context_profile
    if profile in KNOWN_PROFILE_IDS:
        return profile
    return DEFAULT_CONTEXT_PROFILE
