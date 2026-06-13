"""Redis token-bucket rate limit backend."""

from __future__ import annotations

import time
from typing import Any


class RedisRateLimitBackend:
    def __init__(self, client: Any) -> None:
        self._client = client

    def increment(self, bucket_key: str, window_minute: int) -> int:
        redis_key = f"ratelimit:{bucket_key}:{window_minute}"
        count = self._client.incr(redis_key)
        if count == 1:
            self._client.expire(redis_key, 70)
        return int(count)

    @staticmethod
    def current_window_minute() -> int:
        return int(time.time() // 60)

    def ping(self) -> bool:
        return bool(self._client.ping())

    async def increment_async(self, bucket_key: str, window_minute: int) -> int:
        redis_key = f"ratelimit:{bucket_key}:{window_minute}"
        count = await self._client.incr(redis_key)
        if count == 1:
            await self._client.expire(redis_key, 70)
        return int(count)

    async def ping_async(self) -> bool:
        return bool(await self._client.ping())
