"""Cooperative ingest cancellation (checked between files and ingest batches)."""

from __future__ import annotations

import threading
from typing import Callable

from local_rag.ingest.errors import IngestCancelled, IngestPaused

CANCELLED_ERROR = "cancelled:operator_request"
PAUSED_ERROR = "paused:operator_request"


class IngestCancelToken:
    """Thread-safe cancel flag for one ingest job."""

    def __init__(self) -> None:
        self._cancel = threading.Event()
        self._pause = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def request_pause(self) -> None:
        self._pause.set()

    def clear_pause(self) -> None:
        self._pause.clear()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def is_paused(self) -> bool:
        return self._pause.is_set()

    def check_between_files(self) -> None:
        if self.is_cancelled():
            raise IngestCancelled(CANCELLED_ERROR)
        if self.is_paused():
            raise IngestPaused(PAUSED_ERROR)

    def as_check(self) -> Callable[[], None]:
        return self.check_between_files
