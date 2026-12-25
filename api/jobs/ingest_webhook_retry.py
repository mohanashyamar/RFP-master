"""Process a single ingest webhook retry queue entry."""

from __future__ import annotations

import json
from typing import Any


def parse_retry_raw(raw: str) -> dict[str, Any] | None:
    try:
        entry = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return entry if isinstance(entry, dict) else None


def retry_is_due(entry: dict[str, Any], now: float) -> bool:
    return float(entry.get("next_at") or 0) <= now


def retry_fields(entry: dict[str, Any]) -> tuple[str, dict[str, object], int, str | None]:
    url = str(entry.get("url") or "")
    body = dict(entry.get("body") or {})
    attempt = int(entry.get("attempt") or 1)
    org_id = str(entry.get("org_id") or "").strip() or None
    return url, body, attempt, org_id


def deliver_retry(
    client: object,
    *,
    retry_key: str,
    raw: str,
    entry: dict[str, Any],
    post_webhook,
    retry_entry_builder,
    resolve_policy,
    log,
) -> None:
    url, body, attempt, org_id = retry_fields(entry)
    policy = resolve_policy(org_id)
    try:
        post_webhook(url, body, org_id=org_id)
        client.lrem(retry_key, 1, raw)
        log.info("Ingest webhook retry succeeded url=%s attempt=%d org=%s", url, attempt, org_id)
    except Exception as exc:
        log.warning(
            "Ingest webhook retry failed url=%s attempt=%d org=%s error=%s",
            url,
            attempt,
            org_id,
            exc,
        )
        client.lrem(retry_key, 1, raw)
        if attempt < policy.max_attempts:
            client.lpush(
                retry_key,
                retry_entry_builder(url=url, body=body, attempt=attempt + 1, org_id=org_id),
            )
