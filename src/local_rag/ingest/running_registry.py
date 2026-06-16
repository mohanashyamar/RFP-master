"""Track in-flight ingest jobs by collection ``project_id`` (kernel-visible).

In-process guard (threading.Lock) catches same-process concurrent ingests.
Cross-process guard (PID lock file) catches multi-worker deployments where each
OS process has its own in-process state.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

_running: set[str] = set()
_lock = threading.Lock()
_file_locks: dict[str, Path] = {}   # project_id → lock file this process owns

_LOCK_FILENAME = ".ingest.lock"


# ── Cross-process helpers ──────────────────────────────────────────────────────

def _lock_path_for_project(project_id: str) -> Path | None:
    try:
        from local_rag.project.loader import project_dir
        return project_dir(project_id) / _LOCK_FILENAME
    except Exception:
        return None


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    proc_path = Path(f"/proc/{pid}")
    if proc_path.is_dir():
        return True
    if os.name != "nt":
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _file_lock_owner(lock_path: Path) -> int | None:
    """Return PID of the live process holding the lock file, or None."""
    if not lock_path.exists():
        return None
    try:
        pid = int(lock_path.read_text(encoding="utf-8").strip())
        return pid if _is_pid_alive(pid) else None
    except Exception:
        return None


def _try_acquire_file_lock(project_id: str) -> Path | None:
    """
    Atomically create a PID lock file.

    Returns the lock Path on success, None when another live process holds it
    or if the lock path cannot be determined.
    """
    lock_path = _lock_path_for_project(project_id)
    if lock_path is None:
        return None

    # Remove stale lock from a dead process (best-effort; TOCTOU handled by O_EXCL).
    if lock_path.exists():
        owner = _file_lock_owner(lock_path)
        if owner is not None:
            return None   # live process holds the lock
        try:
            lock_path.unlink(missing_ok=True)
        except Exception:
            return None

    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        try:
            os.write(fd, str(os.getpid()).encode("utf-8"))
        finally:
            os.close(fd)
        return lock_path
    except FileExistsError:
        return None
    except Exception:
        return None


def _release_file_lock(lock_path: Path) -> None:
    try:
        lock_path.unlink(missing_ok=True)
    except Exception:
        pass


# ── Public API ─────────────────────────────────────────────────────────────────

def _running_registry_key(project_id: str, org_id: str | None = None) -> str:
    oid = (org_id or "").strip()
    if oid:
        return f"{oid}:{project_id}"
    return project_id


def mark_ingest_started(project_id: str, *, org_id: str | None = None) -> None:
    if not project_id:
        return
    from local_rag.ingest.errors import IngestBusy

    registry_key = _running_registry_key(project_id, org_id)
    with _lock:
        # Same-process guard.
        if registry_key in _running:
            raise IngestBusy(
                f"Ingest is already running for collection {project_id!r}. "
                "Wait for the current ingest to finish.",
            )

        # Cross-process guard.
        file_lock = _try_acquire_file_lock(project_id)
        if file_lock is None:
            lock_path = _lock_path_for_project(project_id)
            if lock_path is not None:
                owner = _file_lock_owner(lock_path)
                if owner is not None:
                    raise IngestBusy(
                        f"Ingest is already running for collection {project_id!r} "
                        f"(process {owner}). "
                        "Wait for the current ingest to finish.",
                    )
            # Lock path unavailable or creation failed for non-contention reason;
            # fall back to in-process guard only.
        else:
            _file_locks[registry_key] = file_lock

        _running.add(registry_key)


def mark_ingest_finished(project_id: str, *, org_id: str | None = None) -> None:
    if not project_id:
        return
    registry_key = _running_registry_key(project_id, org_id)
    with _lock:
        _running.discard(registry_key)
        file_lock = _file_locks.pop(registry_key, None)
    if file_lock is not None:
        _release_file_lock(file_lock)


def is_ingest_running(project_id: str, *, org_id: str | None = None) -> bool:
    if not project_id:
        return False
    registry_key = _running_registry_key(project_id, org_id)
    with _lock:
        if registry_key in _running:
            return True
    # Cross-process check: inspect the lock file.
    lock_path = _lock_path_for_project(project_id)
    if lock_path is not None:
        return _file_lock_owner(lock_path) is not None
    return False


def assert_structure_change_allowed_for_project(project_id: str) -> None:
    if is_ingest_running(project_id):
        raise ValueError(
            f"Ingest is running for collection {project_id!r}. "
            "Wait for ingest to finish before moving or reorganizing this collection.",
        )


def assert_structure_change_allowed_for_node(node_id: str) -> None:
    from local_rag.workspace.loader import load_workspace
    from local_rag.workspace.operations import collection_project_ids_for_scope

    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        return
    if manifest.is_library_node(node) and node.project_id:
        assert_structure_change_allowed_for_project(node.project_id)
        return
    for pid in collection_project_ids_for_scope(node_id):
        assert_structure_change_allowed_for_project(pid)
