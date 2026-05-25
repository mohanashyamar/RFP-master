"""Restart signal handler is injectable (no process exit in unit tests)."""

from __future__ import annotations

from local_rag.runtime.restart_signals import RestartKind, request_restart, set_restart_handler


def test_request_restart_calls_injected_handler() -> None:
    seen: list[RestartKind] = []
    set_restart_handler(lambda kind: seen.append(kind))
    try:
        request_restart(RestartKind.API)
        assert seen == [RestartKind.API]
        request_restart(RestartKind.API_AND_MCP)
        assert seen == [RestartKind.API, RestartKind.API_AND_MCP]
    finally:
        set_restart_handler(None)
