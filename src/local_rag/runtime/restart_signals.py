"""Injectable process restart signals for API config reload."""

from __future__ import annotations

import sys
import threading
import time
from enum import IntEnum
from typing import Callable

_RESTART_API_CODE = 3
_RESTART_ALL_CODE = 4


class RestartKind(IntEnum):
    API = _RESTART_API_CODE
    API_AND_MCP = _RESTART_ALL_CODE


_restart_handler: Callable[[RestartKind], None] | None = None


def set_restart_handler(handler: Callable[[RestartKind], None] | None) -> None:
    global _restart_handler
    _restart_handler = handler


def _default_restart_handler(kind: RestartKind) -> None:
    threading.Thread(
        target=lambda: (time.sleep(0.4), sys.exit(int(kind))),
        daemon=True,
    ).start()


def request_restart(kind: RestartKind) -> None:
    """Schedule a process exit with launcher sentinel code (default) or custom handler."""
    handler = _restart_handler or _default_restart_handler
    handler(kind)
