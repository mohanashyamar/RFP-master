"""HMAC-signed ingest completion webhooks with Redis retry queue."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import uuid

from api.jobs.ingest_webhook_retry import deliver_retry, parse_retry_raw, retry_is_due
from local_rag.db.org_webhook_config_resolve import resolve_webhook_delivery_policy
from local_rag.logger import log

INGEST_WEBHOOK_RETRY_KEY = "ingest:webhook:retry"
_MEMORY_WEBHOOK_RETRY: list[dict[str, object]] = []
_MEMORY_WEBHOOK_RETRY_LOCK = threading.Lock()


def memory_webhook_retry_depth() -> int:
    with _MEMORY_WEBHOOK_RETRY_LOCK:
        return len(_MEMORY_WEBHOOK_RETRY)


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def sign_webhook_payload(payload_bytes: bytes, *, org_id: str | None = None) -> str:
    policy = resolve_webhook_delivery_policy(org_id)
    secret = policy.secret
    if not secret:
        return ""
    digest = hmac.new(secret, payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _post_webhook(url: str, body: dict[str, object], *, org_id: str | None = None) -> None:
    import httpx

    payload_bytes = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    signature = sign_webhook_payload(payload_bytes, org_id=org_id)
    if signature:
        headers["X-Ingest-Signature"] = signature
    policy = resolve_webhook_delivery_policy(org_id)
    with httpx.Client(timeout=policy.timeout_seconds) as client:
        response = client.post(url, content=payload_bytes, headers=headers)
        response.raise_for_status()


def _retry_entry(
    *,
    url: str,
    body: dict[str, object],
    attempt: int,
    org_id: str | None,
) -> str:
    policy = resolve_webhook_delivery_policy(org_id)
    backoff = policy.backoff_seconds
    delay = backoff[min(attempt - 1, len(backoff) - 1)]
    return json.dumps(
        {
            "id": uuid.uuid4().hex,
            "url": url,
            "body": body,
            "attempt": attempt,
            "org_id": (org_id or "").strip() or None,
            "next_at": time.time() + delay,
        }
    )


def enqueue_ingest_webhook(*, url: str, body: dict[str, object], org_id: str | None = None) -> None:
    target = (url or "").strip()
    if not target:
        return
    policy = resolve_webhook_delivery_policy(org_id)
    try:
        _post_webhook(target, body, org_id=org_id)
        log.info("Ingest webhook delivered url=%s job_id=%s org=%s", target, body.get("job_id"), org_id)
        return
    except Exception as exc:
        log.warning("Ingest webhook delivery failed url=%s org=%s error=%s", target, org_id, exc)
    backoff = policy.backoff_seconds
    if not _redis_available():
        with _MEMORY_WEBHOOK_RETRY_LOCK:
            _MEMORY_WEBHOOK_RETRY.append(
                {
                    "url": target,
                    "body": body,
                    "attempt": 1,
                    "org_id": (org_id or "").strip() or None,
                    "next_at": time.time() + backoff[0],
                },
            )
        from local_rag.telemetry.metrics import record_ingest_webhook_retry

        record_ingest_webhook_retry()
        return
    client = _redis_client()
    client.lpush(
        INGEST_WEBHOOK_RETRY_KEY,
        _retry_entry(url=target, body=body, attempt=1, org_id=org_id),
    )
    from local_rag.telemetry.metrics import record_ingest_webhook_retry

    record_ingest_webhook_retry()


def process_webhook_retries(*, limit: int = 20) -> int:
    if not _redis_available():
        return 0
    client = _redis_client()
    raw_items = client.lrange(INGEST_WEBHOOK_RETRY_KEY, 0, max(0, limit - 1))
    processed = 0
    now = time.time()
    for raw in raw_items:
        entry = parse_retry_raw(raw)
        if entry is None:
            client.lrem(INGEST_WEBHOOK_RETRY_KEY, 1, raw)
            continue
        if not retry_is_due(entry, now):
            continue
        deliver_retry(
            client,
            retry_key=INGEST_WEBHOOK_RETRY_KEY,
            raw=raw,
            entry=entry,
            post_webhook=_post_webhook,
            retry_entry_builder=_retry_entry,
            resolve_policy=resolve_webhook_delivery_policy,
            log=log,
        )
        processed += 1
    return processed
