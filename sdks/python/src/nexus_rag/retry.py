"""Retry policy for 429 and 5xx responses."""

from __future__ import annotations

import random
from dataclasses import dataclass

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "PUT", "DELETE", "OPTIONS"})


@dataclass(frozen=True)
class RetryConfig:
    max_retries: int = 3
    backoff_base: float = 0.5
    backoff_max: float = 8.0
    jitter: float = 0.1


def should_retry(method: str, status_code: int, attempt: int, max_retries: int) -> bool:
    if attempt >= max_retries:
        return False
    if status_code not in RETRYABLE_STATUS:
        return False
    if status_code == 429 or status_code in {502, 503, 504}:
        return True
    return method.upper() in IDEMPOTENT_METHODS


def backoff_seconds(attempt: int, config: RetryConfig, retry_after: float | None = None) -> float:
    if retry_after is not None and retry_after >= 0:
        return min(retry_after, config.backoff_max)
    delay = min(config.backoff_max, config.backoff_base * (2**attempt))
    if config.jitter:
        delay += random.uniform(0, config.jitter)
    return delay


def parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        return None
