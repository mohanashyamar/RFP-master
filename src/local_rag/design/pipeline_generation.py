"""Single source of truth for library pipeline generation activation."""

from __future__ import annotations

from local_rag.design.pipeline_topology import resolve_active_pipeline_blocks
from local_rag.design.schema import LibraryDesign


def generator_on_pipeline_path(design: LibraryDesign) -> bool:
    return "generator" in resolve_active_pipeline_blocks(design)


def generation_intent_enabled(design: LibraryDesign) -> bool:
    gen = (design.blocks or {}).get("generator") or {}
    return bool(gen.get("enabled"))


def resolve_generation_enabled(design: LibraryDesign) -> bool:
    """Canonical rule: user intent AND Generator wired on the canvas path from Sources."""
    return generation_intent_enabled(design) and generator_on_pipeline_path(design)


def generation_status_payload(design: LibraryDesign) -> dict[str, bool]:
    on_path = generator_on_pipeline_path(design)
    intent = generation_intent_enabled(design)
    return {
        "generation_enabled": resolve_generation_enabled(design),
        "generation_intent": intent,
        "generator_on_path": on_path,
    }
