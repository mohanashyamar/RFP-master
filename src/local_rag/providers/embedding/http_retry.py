"""Shared bounded retry helper for HTTP embedding providers."""

from __future__ import annotations

import random
import time
from typing import Any

import httpx

from local_rag.logger import log

_RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})
_MAX_RETRY_AFTER_SECONDS = 30.0


def _retry_delay_seconds(attempt: int, response: Any | None = None, *, base_delay: float = 0.5) -> float:
    if response is not None:
        headers = getattr(response, "headers", None) or {}
        raw_after = headers.get("Retry-After") or headers.get("retry-after")
        if raw_after is not None:
            try:
                parsed = float(str(raw_after).strip())
                if parsed > 0:
                    return min(_MAX_RETRY_AFTER_SECONDS, parsed)
            except ValueError:
                pass
    backoff = min(_MAX_RETRY_AFTER_SECONDS, base_delay * (2 ** attempt))
    return backoff + random.uniform(0.0, 0.25)


def post_json_with_retry(
    client: Any,
    url: str,
    *,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    max_retries: int = 3,
    base_delay: float = 0.5,
) -> Any:
    """POST JSON with bounded jittered backoff on transient HTTP/transport failures."""
    attempts = max(1, max_retries + 1)
    for attempt in range(attempts):
        try:
            if headers:
                response = client.post(url, json=payload, headers=headers)
            else:
                response = client.post(url, json=payload)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if attempt >= attempts - 1:
                raise
            delay = _retry_delay_seconds(attempt, base_delay=base_delay)
            log.warning(
                "Embedding HTTP transport error (attempt %d/%d, retry in %.2fs): %s",
                attempt + 1,
                attempts,
                delay,
                exc,
            )
            time.sleep(delay)
            continue

        status_code = getattr(response, "status_code", 200)
        if status_code in _RETRYABLE_STATUS_CODES and attempt < attempts - 1:
            delay = _retry_delay_seconds(attempt, response, base_delay=base_delay)
            log.warning(
                "Embedding HTTP %s (attempt %d/%d, retry in %.2fs) url=%s",
                status_code,
                attempt + 1,
                attempts,
                delay,
                url,
            )
            time.sleep(delay)
            continue

        response.raise_for_status()
        return response
    raise RuntimeError("Embedding HTTP request failed after retries")
