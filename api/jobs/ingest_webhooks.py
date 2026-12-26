"""HMAC-signed ingest completion webhooks with SSRF egress validation and Redis retry queue."""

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
_MAX_MEMORY_WEBHOOK_RETRIES = 500
_MEMORY_WEBHOOK_RETRY: list[dict[str, object]] = []
_MEMORY_WEBHOOK_RETRY_LOCK = threading.Lock()


def memory_webhook_retry_depth(*, org_id: str | None = None) -> int:
    with _MEMORY_WEBHOOK_RETRY_LOCK:
        if not org_id:
            return len(_MEMORY_WEBHOOK_RETRY)
        oid = org_id.strip()
        return sum(1 for item in _MEMORY_WEBHOOK_RETRY if str(item.get("org_id") or "").strip() == oid)


def _redis_client():
    from local_rag.db.redis_client import get_redis_client

    client = get_redis_client(default_url="redis://localhost:6379/0")
    if client is None:
        import redis

        url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
        return redis.from_url(url, decode_responses=True)
    return client


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def sign_webhook_payload(payload_bytes: bytes, *, org_id: str | None = None) -> str:
    policy = resolve_webhook_delivery_policy(org_id)
    secret = policy.secret
    if not secret:
        return ""
    digest = hmac.new(secret, payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _validate_webhook_egress(url: str) -> None:
    from local_rag.security.egress_policy import require_allowed_egress_url

    require_allowed_egress_url(url)


def _post_webhook(url: str, body: dict[str, object], *, org_id: str | None = None) -> None:
    from local_rag.security.egress_policy import create_safe_egress_client

    _validate_webhook_egress(url)
    payload_bytes = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    signature = sign_webhook_payload(payload_bytes, org_id=org_id)
    if signature:
        headers["X-Ingest-Signature"] = signature
    policy = resolve_webhook_delivery_policy(org_id)
    with create_safe_egress_client(timeout=policy.timeout_seconds, follow_redirects=False) as client:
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
    try:
        _validate_webhook_egress(target)
    except ValueError as exc:
        log.warning(
            "[security] Blocked ingest webhook to disallowed egress target url=%s org=%s reason=%s",
            target,
            org_id,
            exc,
        )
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
                    "next_at": time.time() + (backoff[0] if backoff else 5),
                }
            )
            if len(_MEMORY_WEBHOOK_RETRY) > _MAX_MEMORY_WEBHOOK_RETRIES:
                del _MEMORY_WEBHOOK_RETRY[: len(_MEMORY_WEBHOOK_RETRY) - _MAX_MEMORY_WEBHOOK_RETRIES]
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
