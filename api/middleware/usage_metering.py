"""Fire-and-forget usage event emission to Redis stream (no quota enforcement)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

from local_rag.logger import log


def _build_usage_payload(
    *,
    org_id: str | None,
    event_type: str,
    metadata: dict[str, Any] | None,
) -> dict[str, str]:
    payload = {
        "org_id": org_id or "",
        "event_type": event_type,
        "metadata": metadata or {},
        "ts": time.time(),
    }
    return {"data": json.dumps(payload)}


async def _xadd_async(client: Any, payload: dict[str, str]) -> None:
    await client.xadd("usage:events", payload, maxlen=100000, approximate=True)


def emit_usage_event(
    *,
    org_id: str | None,
    event_type: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    if not os.getenv("REDIS_URL", "").strip():
        return
    try:
        from api.middleware.redis_client import get_redis_client

        client = get_redis_client()
        if client is None:
            log.warning(
                "Usage event dropped: Redis client unavailable event_type=%s org_id=%s",
                event_type,
                org_id or "",
            )
            return
        payload = _build_usage_payload(org_id=org_id, event_type=event_type, metadata=metadata)
        client.xadd("usage:events", payload, maxlen=100000, approximate=True)
    except Exception:
        log.warning(
            "Usage event emission failed event_type=%s org_id=%s",
            event_type,
            org_id or "",
            exc_info=True,
        )


async def emit_usage_event_async(
    *,
    org_id: str | None,
    event_type: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    if not os.getenv("REDIS_URL", "").strip():
        return
    try:
        from local_rag.db.redis_client import get_async_redis_client

        client = await get_async_redis_client()
        if client is None:
            log.warning(
                "Usage event dropped: async Redis unavailable event_type=%s org_id=%s",
                event_type,
                org_id or "",
            )
            return
        payload = _build_usage_payload(org_id=org_id, event_type=event_type, metadata=metadata)
        await _xadd_async(client, payload)
    except Exception:
        log.warning(
            "Usage event emission failed event_type=%s org_id=%s",
            event_type,
            org_id or "",
            exc_info=True,
        )


def schedule_usage_event(
    *,
    org_id: str | None,
    event_type: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Emit from sync callers without blocking if a loop is running."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        emit_usage_event(org_id=org_id, event_type=event_type, metadata=metadata)
        return
    loop.create_task(
        emit_usage_event_async(org_id=org_id, event_type=event_type, metadata=metadata),
    )
