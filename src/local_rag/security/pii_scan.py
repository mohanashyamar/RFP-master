"""Pattern-based PII detection for ingest and optional response redaction."""

from __future__ import annotations

import re
from dataclasses import dataclass

_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PHONE_RE = re.compile(
    r"\b(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]?\d{3}[-.\s]?\d{4}\b",
)
_CREDIT_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")

_REDACT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (_EMAIL_RE, "[REDACTED_EMAIL]"),
    (_SSN_RE, "[REDACTED_SSN]"),
    (_PHONE_RE, "[REDACTED_PHONE]"),
    (_CREDIT_CARD_RE, "[REDACTED_PAYMENT]"),
)


@dataclass(frozen=True)
class PiiScanReport:
    categories: tuple[str, ...]

    @property
    def detected(self) -> bool:
        return bool(self.categories)


def scan_text_for_pii(text: str) -> PiiScanReport:
    """Return detected PII categories without mutating input."""
    snippet = text or ""
    hits: list[str] = []
    if _EMAIL_RE.search(snippet):
        hits.append("email")
    if _SSN_RE.search(snippet):
        hits.append("ssn")
    if _PHONE_RE.search(snippet):
        hits.append("phone")
    if _CREDIT_CARD_RE.search(snippet):
        hits.append("payment_card")
    return PiiScanReport(categories=tuple(hits))


def redact_pii_spans(text: str) -> str:
    """Replace known PII patterns with neutral placeholders."""
    cleaned = text or ""
    for pattern, replacement in _REDACT_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned
