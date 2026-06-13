"""Optional LLM document metadata enrichment at ingest (Chroma filter facets)."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from pathlib import Path

from local_rag.runtime_config.access import active_rag_config
from local_rag.ingest.corpus_tags import ALLOWED_CORPUS_TAG_KEYS
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.logger import log

_ENRICH_SYSTEM = (
    "You extract document metadata for a search index. "
    "Reply with a single JSON object only — no markdown, no commentary."
)
_ENRICH_USER_TEMPLATE = """\
Filename: {filename}

Extract JSON with exactly these string keys (use "" when unknown):
  team, doc_year, corpus_type, business_unit

corpus_type examples: policy, pricing, compliance, questionnaire, technical, legal.

Document excerpt:
---
{preview}
---
"""
_PREVIEW_MAX_CHARS = 2000
_enrich_executor: ThreadPoolExecutor | None = None


def _enrich_executor_pool() -> ThreadPoolExecutor:
    global _enrich_executor
    if _enrich_executor is None:
        _enrich_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="doc-enrich")
    return _enrich_executor


def is_enrich_metadata_enabled() -> bool:
    return bool(active_rag_config().ingest.enrich_metadata)


def read_document_preview(filepath: Path, max_chars: int = _PREVIEW_MAX_CHARS) -> str:
    """Best-effort text preview for enrichment (not used for chunking)."""
    ext = filepath.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return ""
    if ext in {".txt", ".md", ".csv", ".html", ".htm", ".xml"}:
        try:
            return filepath.read_text(encoding="utf-8", errors="replace").strip()[:max_chars]
        except OSError:
            return ""
    try:
        from markitdown import MarkItDown

        result = MarkItDown().convert(str(filepath))
        text = (result.text_content or "").strip()
        return text[:max_chars]
    except Exception as exc:
        log.warning("  [enrich] Preview failed for %s: %s", filepath.name, exc)
        return ""


def _parse_enrichment_json(raw: str) -> dict[str, str]:
    text = raw.strip()
    if not text:
        return {}
    candidates = [text]
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        candidates.append(text[start : end + 1])
    parsed: object | None = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            break
        except json.JSONDecodeError:
            continue
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, str] = {}
    for key in ALLOWED_CORPUS_TAG_KEYS:
        value = parsed.get(key)
        if value is None:
            continue
        text_val = str(value).strip()
        if text_val:
            out[key] = text_val
    return out


def extract_document_tags(filename: str, preview: str) -> dict[str, str]:
    """Call LLM once per document; return allowed corpus tag keys."""
    if not preview.strip():
        return {}
    from local_rag.llm import complete_task

    user = _ENRICH_USER_TEMPLATE.format(filename=filename, preview=preview)
    timeout_s = float(os.environ.get("ENRICHMENT_TIMEOUT_S", "30"))
    max_tokens = int(os.environ.get("ENRICHMENT_MAX_TOKENS", "256"))
    try:
        future = _enrich_executor_pool().submit(
            complete_task,
            system=_ENRICH_SYSTEM,
            user=user,
            max_tokens=max_tokens,
        )
        raw = future.result(timeout=timeout_s)
    except FuturesTimeout:
        log.warning(
            f"  [enrich] LLM enrichment timed out after {timeout_s}s — skipping for {filename}"
        )
        return {}
    except Exception as exc:
        log.warning("  [enrich] LLM skipped for %s: %s", filename, exc)
        return {}
    tags = _parse_enrichment_json(raw)
    if tags:
        log.info("  [enrich] %s: %s", filename, tags)
    return tags


def enrich_chunk_payloads(filepath: Path, chunks: list[dict]) -> list[dict]:
    """Attach ``doc_tags`` to every chunk payload when enrichment is enabled."""
    if not chunks or not is_enrich_metadata_enabled():
        return list(chunks)
    preview = read_document_preview(filepath)
    tags = extract_document_tags(filepath.name, preview)
    if not tags:
        return list(chunks)
    tag_copy = dict(tags)
    return [{**item, "doc_tags": tag_copy} for item in chunks]
