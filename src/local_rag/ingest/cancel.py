"""Cooperative ingest cancellation (checked between files and ingest batches)."""

from __future__ import annotations

import threading
from typing import Callable

from local_rag.ingest.errors import IngestCancelled

CANCELLED_ERROR = "cancelled:operator_request"


class IngestCancelToken:
    """Thread-safe cancel flag for one ingest job."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def request_cancel(self) -> None:
        self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def check_between_files(self) -> None:
        if self.is_cancelled():
            raise IngestCancelled(CANCELLED_ERROR)

    def as_check(self) -> Callable[[], None]:
        return self.check_between_files
