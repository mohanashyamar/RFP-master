"""Sample-file chunk preview for RAG Studio (same path as ingest)."""

from __future__ import annotations

from pathlib import Path

from local_rag.ingest.build_db import _process_file_chunks
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

_PASSAGE_MAX_CHARS = 1000


def preview_file_chunks(path: Path, *, max_chunks: int = 3) -> list[dict[str, str]]:
    """Parse and chunk one file; return passage previews matching indexed shape."""
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {path.suffix}")
    payloads = _process_file_chunks(str(path))
    previews: list[dict[str, str]] = []
    for item in payloads[:max_chunks]:
        passage = (item.get("rerank_text") or item.get("embed_text") or "").strip()
        if len(passage) > _PASSAGE_MAX_CHARS:
            passage = passage[:_PASSAGE_MAX_CHARS] + "…"
        previews.append({
            "source": path.name,
            "passage": passage or "(empty passage)",
            "heading": str(item.get("heading") or ""),
        })
    return previews
