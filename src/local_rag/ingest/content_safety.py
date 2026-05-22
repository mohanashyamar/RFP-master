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
    report = ContentSafetyReport(
        original_length=len(original),
        cleaned_length=len(cleaned),
        removed_zero_width=removed,
        suspicious_hits=tuple(hits),
        was_modified=removed > 0,
    )
    return cleaned, report


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def _safety_audit_path() -> Path:
    from local_rag import config

    log_dir = getattr(config, "LOG_DIR", Path("logs"))
    return Path(log_dir) / "content_safety_audit.jsonl"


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
    entry = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "action": action,
        "suspicious_hits": list(report.suspicious_hits),
        "removed_zero_width": report.removed_zero_width,
        "original_length": report.original_length,
        "cleaned_length": report.cleaned_length,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
