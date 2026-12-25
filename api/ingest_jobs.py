"""Shared ingest job state for product and per-project namespaces."""

from __future__ import annotations

import os
import threading
from typing import Literal

from api.ingest_runtime import new_job_state
from local_rag.ingest.cancel import IngestCancelToken
from local_rag.logger import log

IngestNamespace = Literal["product"] | str


def _redis_configured() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


class IngestJobStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, dict] = {
            "product": new_job_state(),
        }
        self._cancel_tokens: dict[str, IngestCancelToken] = {}

    def _ensure_namespace_unlocked(self, ns: str) -> None:
        if ns not in self._jobs:
            log.debug("Ingest namespace created ns=%s", ns)
            self._jobs[ns] = new_job_state()

    def _cancel_token_unlocked(self, ns: str) -> IngestCancelToken:
        self._ensure_namespace_unlocked(ns)
        token = self._cancel_tokens.get(ns)
        if token is None:
            token = IngestCancelToken()
            self._cancel_tokens[ns] = token
        return token

    def ensure_namespace(self, ns: str) -> None:
        with self._lock:
            self._ensure_namespace_unlocked(ns)

    def namespace(self, name: str) -> tuple[dict, threading.RLock]:
        with self._lock:
            self._ensure_namespace_unlocked(name)
            return self._jobs[name], self._lock

    def cancel_token_for(self, ns: str) -> IngestCancelToken:
        with self._lock:
            return self._cancel_token_unlocked(ns)

    def request_cancel(self, ns: str, *, org_id: str | None = None) -> bool:
        with self._lock:
            self._ensure_namespace_unlocked(ns)
            local_running = bool(self._jobs[ns].get("running"))
            if local_running:
                token = self._cancel_token_unlocked(ns)
                token.request_cancel()
                log.info("Ingest cancel requested ns=%s", ns)
        if _redis_configured():
            try:
                from api.jobs.ingest_queue import set_ingest_cancel_requested

                set_ingest_cancel_requested(ns, org_id=org_id)
                if not local_running:
                    log.info("Ingest cancel propagated to Redis ns=%s org=%s", ns, org_id)
                    return True
            except Exception as exc:
                log.warning("Failed to propagate ingest cancel to Redis ns=%s: %s", ns, exc)
        if not local_running:
            log.warning("Cancel requested but no job running ns=%s", ns)
        return local_running

    def reset_cancel_token(self, ns: str) -> None:
        with self._lock:
            self._cancel_tokens.pop(ns, None)

    def request_pause(self, ns: str, *, org_id: str | None = None) -> bool:
        with self._lock:
            self._ensure_namespace_unlocked(ns)
            local_running = bool(self._jobs[ns].get("running"))
            if local_running:
                token = self._cancel_token_unlocked(ns)
                token.request_pause()
        if _redis_configured():
            try:
                from api.jobs.ingest_checkpoints import _pause_key, _redis_client

                _redis_client().set(_pause_key(ns, org_id), "1", ex=86400)
                if not local_running:
                    return True
            except Exception as exc:
                log.warning("Failed to propagate ingest pause to Redis ns=%s: %s", ns, exc)
        return local_running

    def clear_pause(self, ns: str, *, org_id: str | None = None) -> None:
        with self._lock:
            token = self._cancel_tokens.get(ns)
            if token is not None:
                token.clear_pause()
        if _redis_configured():
            try:
                from api.jobs.ingest_checkpoints import _pause_key, _redis_client

                _redis_client().delete(_pause_key(ns, org_id))
            except Exception:
                pass

    def is_pause_requested(self, ns: str, *, org_id: str | None = None) -> bool:
        with self._lock:
            token = self._cancel_tokens.get(ns)
            if token is not None and token.is_paused():
                return True
        if _redis_configured():
            try:
                from api.jobs.ingest_checkpoints import _pause_key, _redis_client

                return bool(_redis_client().exists(_pause_key(ns, org_id)))
            except Exception:
                return False
        return False


job_store = IngestJobStore()
