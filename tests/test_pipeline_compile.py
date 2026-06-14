"""Compile library designs with canvas topology."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.design.compiler import compile_library
from local_rag.design.loader import default_library_design, save_library_design
from local_rag.design.pipeline_generation import (
    generation_intent_enabled,
    resolve_generation_enabled,
)
from local_rag.design.schema import CanvasEdge, LibraryDesign, default_platform_design
from local_rag.project.loader import load_manifest, save_manifest
from local_rag.project.manifest import new_project_manifest


@pytest.fixture
def isolated_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws_dir = projects / "_workspace"
    ws_dir.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.design.loader.workspace_root", lambda: ws_dir)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws_dir)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    yield tmp_path


def test_resolve_generation_requires_path_and_intent() -> None:
    design = default_library_design("lib-a")
    design.blocks["generator"]["enabled"] = True
    design.canvas_edges = [
        CanvasEdge(id="a", source="ingest", target="connect"),
    ]
    assert generation_intent_enabled(design)
    assert resolve_generation_enabled(design) is False


def test_resolve_generation_enabled_when_wired() -> None:
    design = default_library_design("lib-a")
    design.blocks["generator"]["enabled"] = True
    design.canvas_edges = [
        CanvasEdge(id="a", source="ingest", target="retrieve"),
        CanvasEdge(id="b", source="retrieve", target="generator"),
        CanvasEdge(id="c", source="generator", target="connect"),
    ]
    assert resolve_generation_enabled(design) is True


def test_compile_library_records_pipeline_metadata(isolated_library: Path) -> None:
    project_id = "lib-a"
    save_manifest(new_project_manifest(project_id))
    design = default_library_design(project_id)
    design.blocks["generator"]["enabled"] = True
    design.blocks["chunk"]["chunk_tokens"] = 256
    design.canvas_edges = [
        CanvasEdge(id="a", source="ingest", target="retrieve"),
        CanvasEdge(id="b", source="retrieve", target="generator"),
        CanvasEdge(id="c", source="generator", target="connect"),
    ]
    save_library_design(design)
    platform = default_platform_design()
    manifest, issues = compile_library(design, platform=platform, org_id="default")
    assert not any(i.severity == "block" for i in issues)
    pipeline = manifest.retrieval.get("pipeline") or {}
    assert pipeline.get("active_blocks") == ["connect", "generator", "ingest", "retrieve"]
    assert pipeline.get("execution_order")[0] == "ingest"
    assert manifest.generation.get("enabled") is True
    assert manifest.chunking["prose"]["chunk_tokens"] == 512


def test_compile_skipped_chunk_uses_defaults(isolated_library: Path) -> None:
    project_id = "lib-b"
    save_manifest(new_project_manifest(project_id))
    design = default_library_design(project_id)
    design.blocks["chunk"]["chunk_tokens"] = 128
    design.canvas_edges = [
        CanvasEdge(id="a", source="ingest", target="retrieve"),
        CanvasEdge(id="b", source="retrieve", target="connect"),
    ]
    save_library_design(design)
    platform = default_platform_design()
    manifest, issues = compile_library(design, platform=platform, org_id="default")
    assert not any(i.severity == "block" for i in issues)
    assert manifest.chunking["prose"]["chunk_tokens"] == 512
    assert "chunk" not in (manifest.retrieval.get("pipeline") or {}).get("active_blocks", [])
