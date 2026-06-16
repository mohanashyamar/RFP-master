"""Apply canvas topology when compiling library designs to manifests."""

from __future__ import annotations

from collections.abc import Callable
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
        effective[block_id] = _effective_block_payload(block_id, active, raw_blocks, defaults)
    _apply_optional_block_activation(active, effective)
    return effective


def _effective_block_payload(
    block_id: str,
    active: frozenset[str],
    raw_blocks: dict[str, Any],
    defaults: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    default_block = dict(defaults.get(block_id) or {})
    if block_id not in active:
        return default_block
    configured = raw_blocks.get(block_id)
    return dict(configured) if isinstance(configured, dict) else default_block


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


def _enable_retrieve_mode_if_off(retrieve: dict[str, Any], field: str) -> dict[str, Any]:
    updated = dict(retrieve)
    mode = str(updated.get(field, "auto")).strip().lower()
    if mode == "off":
        updated[field] = "on"
    return updated


def _apply_enrich_block(effective: dict[str, dict[str, Any]]) -> None:
    ingest = dict(effective.get("ingest") or {})
    ingest["enrich"] = True
    effective["ingest"] = ingest


def _apply_s3_connector_block(effective: dict[str, dict[str, Any]]) -> None:
    effective["ingest"] = _ensure_ingest_source(dict(effective.get("ingest") or {}), "s3")


def _apply_semantic_chunk_block(effective: dict[str, dict[str, Any]]) -> None:
    chunk = dict(effective.get("chunk") or {})
    chunk["chunker_strategy"] = "semantic"
    effective["chunk"] = chunk


def _apply_multi_hop_block(effective: dict[str, dict[str, Any]]) -> None:
    effective["retrieve"] = _enable_retrieve_mode_if_off(
        dict(effective.get("retrieve") or {}),
        "multi_hop_mode",
    )


def _apply_query_router_block(effective: dict[str, dict[str, Any]]) -> None:
    effective["retrieve"] = _enable_retrieve_mode_if_off(
        dict(effective.get("retrieve") or {}),
        "query_routing_mode",
    )


def _apply_elastic_sparse_block(effective: dict[str, dict[str, Any]]) -> None:
    effective["retrieve"] = _ensure_retrieval_provider(
        dict(effective.get("retrieve") or {}),
        _ELASTIC_SPARSE_PROVIDER,
    )


_OPTIONAL_BLOCK_APPLIERS: dict[str, Callable[[dict[str, dict[str, Any]]], None]] = {
    "enrich": _apply_enrich_block,
    "s3_connector": _apply_s3_connector_block,
    "semantic_chunk": _apply_semantic_chunk_block,
    "multi_hop": _apply_multi_hop_block,
    "query_router": _apply_query_router_block,
    "elastic_sparse": _apply_elastic_sparse_block,
}


def _apply_optional_block_activation(active: frozenset[str], effective: dict[str, dict[str, Any]]) -> None:
    for block_id, apply_block in _OPTIONAL_BLOCK_APPLIERS.items():
        if block_id in active:
            apply_block(effective)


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
