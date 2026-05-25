"""Shared ingest job state for product and bench namespaces."""

from __future__ import annotations

import threading
from typing import Literal

from api.ingest_runtime import new_job_state

IngestNamespace = Literal["product", "bench"]


class IngestJobStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[IngestNamespace, dict] = {
            "product": new_job_state(),
            "bench": new_job_state(),
        }

    def namespace(self, name: IngestNamespace) -> tuple[dict, threading.Lock]:
        return self._jobs[name], self._lock


job_store = IngestJobStore()
