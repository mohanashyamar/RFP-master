"""Typed ingest failures (framework contract)."""

from __future__ import annotations


class DimensionMismatch(RuntimeError):
    """Embedding vector dimension does not match the active collection."""


class IngestBusy(RuntimeError):
    """Concurrent ingest on the same collection is not allowed."""


class IngestCancelled(Exception):
    """Operator or API requested cooperative ingest stop."""


class IngestPaused(Exception):
    """Operator requested cooperative ingest pause (checkpoint preserved)."""


class DocumentParseError(RuntimeError):
    """Base error for unparseable or unreadable source documents."""


class CorruptedDocumentError(DocumentParseError):
    """Source file is corrupted or malformed and cannot be parsed."""


class EncryptedDocumentError(DocumentParseError):
    """Source file is password-protected or encrypted and cannot be parsed."""
