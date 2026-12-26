"""SSE helpers for client-disconnect detection and keepalive heartbeats."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any, TypeVar

from fastapi import Request

T = TypeVar("T")

SSE_KEEPALIVE_FRAME = ": keepalive\n\n"
DEFAULT_KEEPALIVE_INTERVAL_S = 15.0


async def is_client_disconnected(request: Request | None) -> bool:
    if request is None:
        return False
    try:
        return bool(await request.is_disconnected())
    except Exception:
        return False


async def run_blocking_with_keepalive(
    fn: Callable[..., T],
    *args: Any,
    request: Request | None = None,
    interval_seconds: float = DEFAULT_KEEPALIVE_INTERVAL_S,
    **kwargs: Any,
) -> AsyncIterator[tuple[str, Any]]:
    """Run blocking work in a thread while yielding SSE keepalive comments until done."""
    task: asyncio.Task[T] = asyncio.create_task(asyncio.to_thread(fn, *args, **kwargs))
    try:
        while not task.done():
            done, _ = await asyncio.wait({task}, timeout=max(0.1, float(interval_seconds)))
            if done:
                break
            if await is_client_disconnected(request):
                task.cancel()
                yield ("disconnected", None)
                return
            yield ("keepalive", SSE_KEEPALIVE_FRAME)
        result = await task
        yield ("result", result)
    except asyncio.CancelledError:
        task.cancel()
        raise
