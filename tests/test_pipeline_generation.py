"""Tests for canonical generation activation rule."""

from __future__ import annotations

from local_rag.design.loader import default_library_design
from local_rag.design.pipeline_generation import (
    generation_intent_enabled,
    generator_on_pipeline_path,
    resolve_generation_enabled,
)
from local_rag.design.schema import CanvasEdge
from local_rag.design.validator import validate_library_design


def test_intent_without_path_blocks_validation() -> None:
    design = default_library_design("lib-a")
    design.blocks["generator"]["enabled"] = True
    design.canvas_edges = [CanvasEdge(id="a", source="ingest", target="connect")]
    issues = validate_library_design(design)
    assert any(i.code == "PIPELINE_GENERATOR_BYPASSED" and i.severity == "block" for i in issues)


def test_generation_status_fields() -> None:
    design = default_library_design("lib-a")
    assert not resolve_generation_enabled(design)
    design.blocks["generator"]["enabled"] = True
    assert generator_on_pipeline_path(design)
    assert resolve_generation_enabled(design) is True
