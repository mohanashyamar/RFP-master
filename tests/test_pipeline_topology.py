"""Tests for library pipeline canvas topology."""

from __future__ import annotations

from local_rag.design.pipeline_topology import (
    resolve_pipeline_execution_order,
    validate_pipeline_topology,
)
from local_rag.design.schema import CanvasEdge, LibraryDesign


def test_default_execution_order() -> None:
    design = LibraryDesign(project_id="lib-a")
    assert resolve_pipeline_execution_order(design) == [
        "ingest",
        "chunk",
        "retrieve",
        "generator",
        "connect",
    ]


def test_cycle_is_blocking() -> None:
    design = LibraryDesign(
        project_id="lib-a",
        canvas_edges=[
            CanvasEdge(id="a", source="ingest", target="chunk"),
            CanvasEdge(id="b", source="chunk", target="ingest"),
        ],
    )
    issues = validate_pipeline_topology(design)
    assert any(i.code == "PIPELINE_CYCLE" and i.severity == "block" for i in issues)


def test_custom_forward_edges_warn_on_skip() -> None:
    design = LibraryDesign(
        project_id="lib-a",
        canvas_edges=[
            CanvasEdge(id="a", source="ingest", target="retrieve"),
            CanvasEdge(id="b", source="retrieve", target="generator"),
            CanvasEdge(id="c", source="generator", target="connect"),
        ],
    )
    issues = validate_pipeline_topology(design)
    assert any(i.code == "PIPELINE_DISCONNECTED_BLOCK" for i in issues)
    order = resolve_pipeline_execution_order(design)
    assert order[0] == "ingest"
    assert "retrieve" in order
