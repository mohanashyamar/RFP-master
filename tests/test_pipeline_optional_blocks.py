"""Optional pipeline extension blocks on canvas."""

from __future__ import annotations

from local_rag.design.loader import default_library_design
from local_rag.design.pipeline_compile import effective_library_blocks
from local_rag.design.schema import CanvasEdge, LibraryDesign


def _design_with_enrich_path(project_id: str = "lib-opt") -> LibraryDesign:
    design = LibraryDesign(project_id=project_id)
    design.blocks = default_library_design(project_id).blocks
    design.canvas_edges = [
        CanvasEdge(id="e1", source="ingest", target="enrich"),
        CanvasEdge(id="e2", source="enrich", target="chunk"),
        CanvasEdge(id="e3", source="chunk", target="retrieve"),
        CanvasEdge(id="e4", source="retrieve", target="generator"),
        CanvasEdge(id="e5", source="generator", target="connect"),
    ]
    return design


def test_enrich_on_path_activates_ingest_enrich() -> None:
    design = _design_with_enrich_path()
    effective = effective_library_blocks(design)
    assert effective["ingest"]["enrich"] is True


def test_multi_hop_on_path_enables_retrieve_mode() -> None:
    design = LibraryDesign(project_id="lib-mh")
    design.blocks = default_library_design("lib-mh").blocks
    design.blocks["retrieve"]["multi_hop_mode"] = "off"
    design.canvas_edges = [
        CanvasEdge(id="e1", source="ingest", target="chunk"),
        CanvasEdge(id="e2", source="chunk", target="multi_hop"),
        CanvasEdge(id="e3", source="multi_hop", target="retrieve"),
        CanvasEdge(id="e4", source="retrieve", target="generator"),
        CanvasEdge(id="e5", source="generator", target="connect"),
    ]
    effective = effective_library_blocks(design)
    assert effective["retrieve"]["multi_hop_mode"] == "on"


def test_s3_connector_on_path_adds_ingest_source() -> None:
    design = LibraryDesign(project_id="lib-s3")
    design.blocks = default_library_design("lib-s3").blocks
    design.canvas_edges = [
        CanvasEdge(id="e1", source="ingest", target="s3_connector"),
        CanvasEdge(id="e2", source="s3_connector", target="chunk"),
        CanvasEdge(id="e3", source="chunk", target="retrieve"),
        CanvasEdge(id="e4", source="retrieve", target="generator"),
        CanvasEdge(id="e5", source="generator", target="connect"),
    ]
    effective = effective_library_blocks(design)
    sources = effective["ingest"]["sources"]
    assert "s3" in (sources if isinstance(sources, list) else sources.split(","))


def test_query_router_on_path_enables_retrieve_routing() -> None:
    design = LibraryDesign(project_id="lib-qr")
    design.blocks = default_library_design("lib-qr").blocks
    design.blocks["retrieve"]["query_routing_mode"] = "off"
    design.canvas_edges = [
        CanvasEdge(id="e1", source="ingest", target="chunk"),
        CanvasEdge(id="e2", source="chunk", target="query_router"),
        CanvasEdge(id="e3", source="query_router", target="retrieve"),
        CanvasEdge(id="e4", source="retrieve", target="generator"),
        CanvasEdge(id="e5", source="generator", target="connect"),
    ]
    effective = effective_library_blocks(design)
    assert effective["retrieve"]["query_routing_mode"] == "on"


def test_elastic_sparse_on_path_adds_retrieval_provider() -> None:
    design = LibraryDesign(project_id="lib-es")
    design.blocks = default_library_design("lib-es").blocks
    design.canvas_edges = [
        CanvasEdge(id="e1", source="ingest", target="chunk"),
        CanvasEdge(id="e2", source="chunk", target="elastic_sparse"),
        CanvasEdge(id="e3", source="elastic_sparse", target="retrieve"),
        CanvasEdge(id="e4", source="retrieve", target="generator"),
        CanvasEdge(id="e5", source="generator", target="connect"),
    ]
    effective = effective_library_blocks(design)
    providers = effective["retrieve"]["retrieval_providers"]
    assert "elastic-sparse" in providers


def test_elastic_sparse_compiles_to_manifest_providers() -> None:
    from local_rag.design.compiler_blocks import retrieval_settings

    block = {"retrieval_providers": ["chroma-dense", "bm25-sparse", "elastic-sparse"]}
    manifest_retrieval = retrieval_settings(block, rerank_id="test-rerank")
    assert manifest_retrieval["providers"] == ["chroma-dense", "bm25-sparse", "elastic-sparse"]


def test_retrieval_env_includes_providers() -> None:
    from local_rag.project.loader_retrieval_env import retrieval_env_updates

    updates = retrieval_env_updates({
        "providers": ["chroma-dense", "elastic-sparse"],
    })
    assert updates["RETRIEVAL_PROVIDERS"] == "chroma-dense,elastic-sparse"
