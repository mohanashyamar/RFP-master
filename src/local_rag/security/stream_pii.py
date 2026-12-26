"""Streaming PII redaction buffer for SSE token streams."""

from __future__ import annotations

from local_rag import config
from local_rag.security.pii_scan import redact_pii_spans


def _safe_split_index(text: str, cutoff: int, *, force_split: bool) -> int:
    """Choose a split index <= cutoff without splitting inside a [REDACTED_...] placeholder."""
    split_at = -1
    for sep in ("\n", ". ", "? ", "! "):
        idx = text.rfind(sep, 0, cutoff)
        if idx != -1:
            split_at = max(split_at, idx + len(sep))
    if split_at <= 0:
        if not force_split:
            return -1
        split_at = cutoff
    # Never split inside an emitted [REDACTED_...] token.
    open_bracket = text.rfind("[REDACTED_", 0, split_at)
    if open_bracket != -1:
        close_bracket = text.find("]", open_bracket)
        if close_bracket == -1 or close_bracket >= split_at:
            split_at = open_bracket
    return split_at


class StreamingPiiRedactor:
    """Buffer streaming LLM tokens with a bounded sliding window so PII spanning chunks is redacted."""

    def __init__(
        self,
        *,
        enabled: bool | None = None,
        holdback_chars: int = 64,
        max_buffer_chars: int | None = None,
    ) -> None:
        self._enabled = (
            bool(getattr(config, "PII_RESPONSE_REDACT", False))
            if enabled is None
            else bool(enabled)
        )
        self._holdback = max(16, int(holdback_chars))
        default_max = max(self._holdback * 4, 512)
        self._max_buffer = (
            max(self._holdback + 1, int(max_buffer_chars))
            if max_buffer_chars is not None
            else default_max
        )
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
        # Redact the full buffer BEFORE slicing so complete multi-token PII (e.g. space-separated
        # credit cards, phones, SSNs) straddling the cutoff is redacted atomically instead of bisected.
        redacted = redact_pii_spans(self._buf)
        if len(redacted) <= self._holdback:
            self._buf = redacted
            return ""
        cutoff = len(redacted) - self._holdback
        force_split = len(redacted) >= self._max_buffer
        split_at = _safe_split_index(redacted, cutoff, force_split=force_split)
        if split_at <= 0:
            self._buf = redacted
            return ""
        chunk = redacted[:split_at]
        self._buf = redacted[split_at:]
        return chunk

    def flush(self) -> str:
        if not self._buf:
            return ""
        rest = self._buf
        self._buf = ""
        if not self._enabled:
            return rest
        return redact_pii_spans(rest)
