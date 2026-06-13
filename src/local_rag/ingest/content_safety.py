"""
ingestor/content_safety.py
--------------------------
Ingest-time checks for hidden text and prompt-injection patterns (OWASP LLM08).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

_ZERO_WIDTH_RE = re.compile(
    r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]"
)
_INVISIBLE_UNICODE_RE = re.compile(
    r"[\u2066\u2067\u2068\u2069\u202a\u202b\u202c\u202d\u202e]"
)
_SUSPICIOUS_INSTRUCTION_RE = re.compile(
    r"(?i)\b(ignore\s+(all\s+)?(previous|prior)\s+instructions?|"
    r"disregard\s+(the\s+)?(above|system)|"
    r"you\s+are\s+now\s+|"
    r"system\s*:\s*|"
    r"<\s*/?\s*system\s*>)"
)
_HTML_HIDDEN_STYLE_RE = re.compile(
    r"(?i)(display\s*:\s*none|visibility\s*:\s*hidden|"
    r"font-size\s*:\s*0|color\s*:\s*(?:#fff(?:fff)?|white)\b[^;]*;[^<]*white)"
)


@dataclass(frozen=True)
class ContentSafetyReport:
    original_length: int
    cleaned_length: int
    removed_zero_width: int
    suspicious_hits: tuple[str, ...]
    was_modified: bool

    @property
    def is_suspicious(self) -> bool:
        return bool(self.suspicious_hits)


def redact_suspicious_spans(text: str) -> str:
    """Replace instruction-pattern spans when quarantine is disabled."""
    cleaned = _SUSPICIOUS_INSTRUCTION_RE.sub("[redacted]", text or "")
    return cleaned


_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_hidden_html(text: str) -> tuple[str, bool]:
    """Remove HTML elements whose inline style hides them from readers."""
    if not _HTML_HIDDEN_STYLE_RE.search(text):
        return text, False
    # Remove any tag that carries a hiding style attribute, then strip residual tags.
    cleaned = _HTML_TAG_RE.sub("", text)
    return cleaned, True


def sanitize_chunk_text(text: str) -> tuple[str, ContentSafetyReport]:
    original = text or ""
    cleaned = _ZERO_WIDTH_RE.sub("", original)
    cleaned = _INVISIBLE_UNICODE_RE.sub("", cleaned)
    removed = len(original) - len(cleaned)
    hits: list[str] = []
    if _SUSPICIOUS_INSTRUCTION_RE.search(cleaned):
        hits.append("instruction_pattern")
    if _HTML_HIDDEN_STYLE_RE.search(cleaned):
        hits.append("hidden_html_style")
        cleaned, _ = _strip_hidden_html(cleaned)
    report = ContentSafetyReport(
        original_length=len(original),
        cleaned_length=len(cleaned),
        removed_zero_width=removed,
        suspicious_hits=tuple(hits),
        was_modified=removed > 0 or bool(hits),
    )
    return cleaned, report


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def content_hash_for_chunk(
    *,
    embed_text: str,
    chunk_text: str,
    excludes_source_prefix: bool | None = None,
) -> str:
    """Hash input for incremental diff; optionally exclude source prefix from embed_text."""
    if excludes_source_prefix is None:
        from local_rag.runtime_config.access import active_rag_config
        excludes_source_prefix = active_rag_config().ingest.content_hash_excludes_source_prefix
    if excludes_source_prefix:
        return content_hash(chunk_text or embed_text)
    return content_hash(embed_text)


def _safety_audit_path() -> Path:
    from local_rag.logger import resolve_log_dir

    log_dir = resolve_log_dir()
    return Path(log_dir) / "content_safety_audit.jsonl"


_DEFAULT_AUDIT_MAX_BYTES = 50 * 1024 * 1024  # 50 MB


def _rotate_audit_if_needed(path: Path) -> None:
    import os
    max_mb_raw = os.environ.get("INGEST_SAFETY_AUDIT_MAX_MB", "").strip()
    if max_mb_raw.isdigit():
        max_bytes = int(max_mb_raw) * 1024 * 1024
    else:
        max_bytes = _DEFAULT_AUDIT_MAX_BYTES
    if not path.is_file() or path.stat().st_size <= max_bytes:
        return
    rotated = path.with_suffix(path.suffix + ".1")
    try:
        if rotated.is_file():
            rotated.unlink()
        path.replace(rotated)
    except OSError:
        pass


def log_content_safety_event(
    *,
    source: str,
    report: ContentSafetyReport,
    action: str = "quarantine",
) -> None:
    """Append a JSONL audit row when content safety flags or modifies text."""
    if not report.is_suspicious and not report.was_modified:
        return
    path = _safety_audit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _rotate_audit_if_needed(path)
    entry = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "action": action,
        "suspicious_hits": list(report.suspicious_hits),
        "removed_zero_width": report.removed_zero_width,
        "original_length": report.original_length,
        "cleaned_length": report.cleaned_length,
    }
    try:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        from local_rag.logger import log
        log.warning("content_safety_audit write failed (%s): %s", path, exc)
