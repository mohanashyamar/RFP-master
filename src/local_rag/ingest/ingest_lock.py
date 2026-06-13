"""Cross-process ingest lock (file-based) for multi-worker deployments."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path

from local_rag.ingest.errors import IngestBusy
from local_rag.logger import log

_LOCK_NAME = "ingest.lock"


@contextmanager
def ingest_file_lock(
    db_path: Path,
    *,
    label: str,
    project_id: str | None = None,
) -> Iterator[None]:
    """
    Exclusive lock under the vector DB directory.

    Raises ``IngestBusy`` when another process holds the lock.
    """
    db_path.mkdir(parents=True, exist_ok=True)
    lock_name = f"ingest.{project_id}.lock" if project_id else _LOCK_NAME
    lock_path = db_path.resolve() / lock_name
    handle = open(lock_path, "a+b")
    try:
        if sys.platform == "win32":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise IngestBusy(
                    f"Ingest is already running ({label!r}). "
                    "Wait for the current ingest to finish.",
                ) from exc
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise IngestBusy(
                    f"Ingest is already running ({label!r}). "
                    "Wait for the current ingest to finish.",
                ) from exc
        log.debug("ingest file lock acquired: %s", lock_path)
        yield
    finally:
        if sys.platform == "win32":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        handle.close()
