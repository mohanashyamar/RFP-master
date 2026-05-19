"""Friendly empty-search diagnostics for end users."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from local_rag import vectorstore
from local_rag.project.context import resolve_uploads_dir
from local_rag.project.loader import load_manifest
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS


def diagnose_empty_search(project_id: str, query: str) -> dict[str, Any]:
    manifest = load_manifest(project_id)
    hints: list[dict[str, str]] = []
    chunk_count = 0
    if vectorstore.is_ready():
        chunk_count = vectorstore.status().chunk_count
    if chunk_count == 0:
        hints.append({
            "title": "No indexed content yet",
            "body": "Add files and run indexing before searching.",
            "action": "Index files",
        })
    uploads = resolve_uploads_dir()
    pending = [
        f.name for f in uploads.rglob("*")
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ] if uploads.is_dir() else []
    if pending:
        hints.append({
            "title": "Files waiting to be indexed",
            "body": f"{len(pending)} file(s) are uploaded but not indexed yet.",
            "action": "Run indexing",
        })
    if manifest and manifest.index_fingerprint is None and chunk_count > 0:
        hints.append({
            "title": "Index metadata out of date",
            "body": "Run indexing again or apply settings to refresh status.",
            "action": "Apply settings",
        })
    if not query.strip():
        hints.append({
            "title": "Enter a question",
            "body": "Type what you want to find in your knowledge base.",
            "action": "Type a query",
        })
    elif chunk_count > 0 and len(query.strip()) < 3:
        hints.append({
            "title": "Try a longer question",
            "body": "Very short queries often miss relevant passages.",
            "action": "Expand your question",
        })
    if not hints:
        hints.append({
            "title": "No strong matches",
            "body": "Try different wording, a narrower topic, or add more source documents.",
            "action": "Rephrase question",
        })
    return {
        "query": query,
        "chunk_count": chunk_count,
        "pending_uploads": len(pending),
        "hints": hints,
    }
