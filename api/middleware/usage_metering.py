"""Fire-and-forget usage event emission to Redis stream (no quota enforcement)."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from api.middleware.redis_client import get_redis_client


def emit_usage_event(
    *,
    org_id: str | None,
    event_type: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    if not os.getenv("REDIS_URL", "").strip():
        return
    try:
        client = get_redis_client()
        if client is None:
            return
        payload = {
            "org_id": org_id or "",
            "event_type": event_type,
            "metadata": metadata or {},
            "ts": time.time(),
        }
        client.xadd("usage:events", {"data": json.dumps(payload)}, maxlen=100000, approximate=True)
    except Exception:
        return
