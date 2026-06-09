"""Invoke registered ChunkEnricher plugins during ingest."""

from __future__ import annotations

import asyncio
from pathlib import Path

from local_rag.contracts.enricher import EnrichContext
from local_rag.contracts.parser import Chunk
from local_rag.ingest.pipeline_scope import resolve_ingest_project_id
from local_rag.logger import log


def _instantiate_enricher(cls: type) -> object | None:
    try:
        return cls()
    except TypeError:
        return cls


async def _enrich_chunk_async(enricher: object, chunk: Chunk, context: EnrichContext) -> Chunk:
    result = enricher.enrich(chunk, context)
    if asyncio.iscoroutine(result):
        return await result
    return result


def apply_plugin_enrichers(filepath: Path, chunks: list[dict]) -> list[dict]:
    """Run registered enricher plugins over parsed chunk payloads."""
    from local_rag.plugins.registry import get_enricher_registry

    registry = get_enricher_registry()
    if not registry or not chunks:
        return list(chunks)
    project_id = resolve_ingest_project_id(None) or ""
    context = EnrichContext(project_id=project_id, extra={"source_path": str(filepath)})
    enriched: list[dict] = []
    for item in chunks:
        chunk = Chunk(
            text=str(item.get("embed_text") or ""),
            metadata={k: v for k, v in item.items() if k != "embed_text"},
        )
        for cls in registry.values():
            enricher = _instantiate_enricher(cls)
            if enricher is None:
                continue
            try:
                chunk = asyncio.run(_enrich_chunk_async(enricher, chunk, context))
            except Exception as exc:
                log.warning("Chunk enricher %s failed for %s: %s", cls.__name__, filepath.name, exc)
        payload = dict(chunk.metadata)
        payload["embed_text"] = chunk.text
        enriched.append(payload)
    return enriched
