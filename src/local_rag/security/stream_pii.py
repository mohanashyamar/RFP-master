"""Streaming PII redaction buffer for SSE token streams."""

from __future__ import annotations

from local_rag import config
from local_rag.security.pii_scan import redact_pii_spans


class StreamingPiiRedactor:
    """Buffer streaming LLM tokens with a holdback window so PII spanning chunks is redacted before emission."""

    def __init__(self, *, enabled: bool | None = None, holdback_chars: int = 64) -> None:
        self._enabled = (
            bool(getattr(config, "PII_RESPONSE_REDACT", False))
            if enabled is None
            else bool(enabled)
        )
        self._holdback = max(16, int(holdback_chars))
        self._buf = ""

    @property
    def enabled(self) -> bool:
        return self._enabled

    def feed(self, token: str) -> str:
        if not token:
            return ""
        if not self._enabled:
            return token
        self._buf += token
        if len(self._buf) <= self._holdback:
            return ""
        cutoff = len(self._buf) - self._holdback
        split_at = -1
        for sep in ("\n", ". ", "? ", "! ", " "):
            idx = self._buf.rfind(sep, 0, cutoff)
            if idx != -1:
                split_at = max(split_at, idx + len(sep))
        if split_at <= 0:
            return ""
        chunk = self._buf[:split_at]
        self._buf = self._buf[split_at:]
        return redact_pii_spans(chunk)

    def flush(self) -> str:
        if not self._buf:
            return ""
        rest = self._buf
        self._buf = ""
        if not self._enabled:
            return rest
        return redact_pii_spans(rest)
