"""Async bridge for sync MCP tool handlers."""

from __future__ import annotations

import asyncio

from services.mcp_gateway.async_bridge import run_coroutine_sync


async def _sample_coro(value: int) -> int:
    await asyncio.sleep(0)
    return value + 1


def test_run_coroutine_sync_without_running_loop() -> None:
    assert run_coroutine_sync(_sample_coro(1)) == 2


def test_run_coroutine_sync_from_running_loop() -> None:
    async def _runner() -> int:
        await asyncio.sleep(0)
        return run_coroutine_sync(_sample_coro(3))

    assert asyncio.run(_runner()) == 4
