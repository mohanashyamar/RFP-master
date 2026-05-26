"""Shared ingest job state for product, bench, and per-project namespaces."""

from __future__ import annotations

import threading
from typing import Literal

from api.ingest_runtime import new_job_state
from local_rag.ingest.cancel import IngestCancelToken

IngestNamespace = Literal["product", "bench"] | str


class IngestJobStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict] = {
            "product": new_job_state(),
            "bench": new_job_state(),
        }
        self._cancel_tokens: dict[str, IngestCancelToken] = {}

    def _ensure_namespace_unlocked(self, ns: str) -> None:
        if ns not in self._jobs:
            self._jobs[ns] = new_job_state()

    def ensure_namespace(self, ns: str) -> None:
        with self._lock:
            self._ensure_namespace_unlocked(ns)

    def namespace(self, name: str) -> tuple[dict, threading.Lock]:
        with self._lock:
            self._ensure_namespace_unlocked(name)
            return self._jobs[name], self._lock

    def cancel_token_for(self, ns: str) -> IngestCancelToken:
        with self._lock:
            self._ensure_namespace_unlocked(ns)
            token = self._cancel_tokens.get(ns)
            if token is None:
                token = IngestCancelToken()
                self._cancel_tokens[ns] = token
            return token

    def request_cancel(self, ns: str) -> bool:
        with self._lock:
            self._ensure_namespace_unlocked(ns)
            if not self._jobs[ns].get("running"):
                return False
            token = self._cancel_tokens.get(ns)
            if token is None:
                token = IngestCancelToken()
                self._cancel_tokens[ns] = token
            token.request_cancel()
            return True

    def reset_cancel_token(self, ns: str) -> None:
        with self._lock:
            self._cancel_tokens.pop(ns, None)


job_store = IngestJobStore()
