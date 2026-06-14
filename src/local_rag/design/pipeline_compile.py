"""Apply canvas topology when compiling library designs to manifests."""

from __future__ import annotations

from typing import Any

from local_rag.design.loader import default_library_design
from local_rag.design.pipeline_generation import generation_status_payload
from local_rag.design.pipeline_topology import (
    DEFAULT_PIPELINE_BLOCKS,
    resolve_active_pipeline_blocks,
    resolve_pipeline_execution_order,
)
from local_rag.design.schema import LibraryDesign


def effective_library_blocks(design: LibraryDesign) -> dict[str, dict[str, Any]]:
    """Map canvas topology to block payloads used during compile."""
    defaults = default_library_design(design.project_id).blocks
    active = resolve_active_pipeline_blocks(design)
    raw_blocks = design.blocks or {}
    effective: dict[str, dict[str, Any]] = {}
    for block_id in DEFAULT_PIPELINE_BLOCKS:
        default_block = dict(defaults.get(block_id) or {})
        if block_id in active:
            configured = raw_blocks.get(block_id)
            effective[block_id] = dict(configured) if isinstance(configured, dict) else default_block
        else:
            effective[block_id] = default_block
    _apply_optional_block_activation(active, effective)
    return effective


def _ensure_ingest_source(ingest: dict[str, Any], source_id: str) -> dict[str, Any]:
    raw = ingest.get("sources")
    if isinstance(raw, list):
        if source_id not in raw:
            ingest["sources"] = [*raw, source_id]
    elif isinstance(raw, str):
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if source_id not in parts:
            ingest["sources"] = ",".join([*parts, source_id])
    else:
        ingest["sources"] = [source_id]
    return ingest


_DEFAULT_RETRIEVAL_PROVIDERS = ("chroma-dense", "bm25-sparse")
_ELASTIC_SPARSE_PROVIDER = "elastic-sparse"


def _ensure_retrieval_provider(retrieve: dict[str, Any], provider_id: str) -> dict[str, Any]:
    raw = retrieve.get("retrieval_providers")
    if isinstance(raw, list):
        providers = [str(p).strip() for p in raw if str(p).strip()]
    else:
        providers = list(_DEFAULT_RETRIEVAL_PROVIDERS)
    if provider_id not in providers:
        providers.append(provider_id)
    retrieve["retrieval_providers"] = providers
    return retrieve


def _apply_optional_block_activation(active: frozenset[str], effective: dict[str, dict[str, Any]]) -> None:
    if "enrich" in active:
        ingest = dict(effective.get("ingest") or {})
        ingest["enrich"] = True
        effective["ingest"] = ingest
    if "s3_connector" in active:
        ingest = _ensure_ingest_source(dict(effective.get("ingest") or {}), "s3")
        effective["ingest"] = ingest
    if "semantic_chunk" in active:
        chunk = dict(effective.get("chunk") or {})
        chunk["chunker_strategy"] = "semantic"
        effective["chunk"] = chunk
    if "multi_hop" in active:
        retrieve = dict(effective.get("retrieve") or {})
        mode = str(retrieve.get("multi_hop_mode", "auto")).strip().lower()
        if mode == "off":
            retrieve["multi_hop_mode"] = "on"
        effective["retrieve"] = retrieve
    if "query_router" in active:
        retrieve = dict(effective.get("retrieve") or {})
        routing = str(retrieve.get("query_routing_mode", "auto")).strip().lower()
        if routing == "off":
            retrieve["query_routing_mode"] = "on"
        effective["retrieve"] = retrieve
    if "elastic_sparse" in active:
        retrieve = _ensure_retrieval_provider(
            dict(effective.get("retrieve") or {}),
            _ELASTIC_SPARSE_PROVIDER,
        )
        effective["retrieve"] = retrieve


def pipeline_manifest_metadata(design: LibraryDesign) -> dict[str, Any]:
    return {
        "execution_order": resolve_pipeline_execution_order(design),
        "active_blocks": sorted(resolve_active_pipeline_blocks(design)),
        **generation_status_payload(design),
    }


def attach_pipeline_metadata(slice_data: dict[str, Any], design: LibraryDesign) -> dict[str, Any]:
    retrieval = dict(slice_data.get("retrieval") or {})
    retrieval["pipeline"] = pipeline_manifest_metadata(design)
    return {**slice_data, "retrieval": retrieval}
