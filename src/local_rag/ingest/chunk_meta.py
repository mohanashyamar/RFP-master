"""Map normalized ingest chunk payloads to ChromaDB metadata rows."""

from __future__ import annotations

from local_rag.ingest.corpus_tags import merge_corpus_tags_into_meta

_OPTIONAL_META_KEYS = (
    "rerank_text",
    "content_hash",
    "ingest_source",
    "section_id",
    "parent_text",
)


def chunk_item_to_chroma_meta(
    item: dict,
    *,
    source: str,
    file_type: str,
    doc_hash: str,
    ingested_at: str,
    chunk_index: int,
) -> dict:
    """Build a Chroma metadata dict from a ``_process_file_chunks`` payload item."""
    meta_row: dict = {
        "source": source,
        "type": file_type,
        "page": item["page"],
        "total": item["total"],
        "heading": item.get("heading", ""),
        "doc_hash": doc_hash,
        "ingested_at": ingested_at,
        "chunk_index": chunk_index,
    }
    for key in _OPTIONAL_META_KEYS:
        value = item.get(key)
        if value:
            meta_row[key] = value
    doc_tags = item.get("doc_tags")
    if isinstance(doc_tags, dict):
        merge_corpus_tags_into_meta(meta_row, doc_tags)
    return meta_row
