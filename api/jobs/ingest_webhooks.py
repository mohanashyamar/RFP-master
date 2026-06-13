"""HMAC-signed ingest completion webhooks with Redis retry queue."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
import uuid

from local_rag.logger import log

INGEST_WEBHOOK_RETRY_KEY = "ingest:webhook:retry"
_MAX_ATTEMPTS = 3
_BACKOFF_SECONDS = (5, 30, 120)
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


def _webhook_secret() -> bytes:
    return os.getenv("INGEST_WEBHOOK_SECRET", "").strip().encode("utf-8")


def sign_webhook_payload(payload_bytes: bytes) -> str:
    secret = _webhook_secret()
    if not secret:
        return ""
    digest = hmac.new(secret, payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _post_webhook(url: str, body: dict[str, object]) -> None:
    import httpx

    payload_bytes = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    signature = sign_webhook_payload(payload_bytes)
    if signature:
        headers["X-Ingest-Signature"] = signature
    timeout = float(os.getenv("INGEST_WEBHOOK_TIMEOUT_SECONDS", "10") or "10")
    with httpx.Client(timeout=timeout) as client:
        response = client.post(url, content=payload_bytes, headers=headers)
        response.raise_for_status()


def _retry_entry(*, url: str, body: dict[str, object], attempt: int) -> str:
    return json.dumps(
        {
            "id": uuid.uuid4().hex,
            "url": url,
            "body": body,
            "attempt": attempt,
            "next_at": time.time() + _BACKOFF_SECONDS[min(attempt, len(_BACKOFF_SECONDS) - 1)],
        }
    )


def enqueue_ingest_webhook(*, url: str, body: dict[str, object]) -> None:
    target = (url or "").strip()
    if not target:
        return
    try:
        _post_webhook(target, body)
        log.info("Ingest webhook delivered url=%s job_id=%s", target, body.get("job_id"))
        return
    except Exception as exc:
        log.warning("Ingest webhook delivery failed url=%s error=%s", target, exc)
    if not _redis_available():
        with _MEMORY_WEBHOOK_RETRY_LOCK:
            _MEMORY_WEBHOOK_RETRY.append(
                {"url": target, "body": body, "attempt": 1, "next_at": time.time() + _BACKOFF_SECONDS[0]},
            )
        from local_rag.telemetry.metrics import record_ingest_webhook_retry

        record_ingest_webhook_retry()
        return
    client = _redis_client()
    client.lpush(INGEST_WEBHOOK_RETRY_KEY, _retry_entry(url=target, body=body, attempt=1))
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
        try:
            entry = json.loads(raw)
        except json.JSONDecodeError:
            client.lrem(INGEST_WEBHOOK_RETRY_KEY, 1, raw)
            continue
        if float(entry.get("next_at") or 0) > now:
            continue
        url = str(entry.get("url") or "")
        body = dict(entry.get("body") or {})
        attempt = int(entry.get("attempt") or 1)
        client.lrem(INGEST_WEBHOOK_RETRY_KEY, 1, raw)
        try:
            _post_webhook(url, body)
            log.info("Ingest webhook retry succeeded url=%s attempt=%d", url, attempt)
        except Exception as exc:
            log.warning("Ingest webhook retry failed url=%s attempt=%d error=%s", url, attempt, exc)
            if attempt < _MAX_ATTEMPTS:
                client.lpush(
                    INGEST_WEBHOOK_RETRY_KEY,
                    _retry_entry(url=url, body=body, attempt=attempt + 1),
                )
        processed += 1
    return processed
