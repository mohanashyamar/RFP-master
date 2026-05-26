"""Per-project file-hash state for file-level ingest skip."""

from __future__ import annotations

import json
import os
from pathlib import Path

INGEST_STATE_FILENAME = "ingest_state.json"
INGEST_STATE_TMP = "ingest_state.json.tmp"
INGEST_STATE_VERSION = 2


def _state_path(project_id: str) -> Path:
    from local_rag.project.loader import project_dir

    return project_dir(project_id) / INGEST_STATE_FILENAME


def _parse_state_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, dict):
        return {}
    version = raw.get("version", 1)
    if version != INGEST_STATE_VERSION:
        return {}
    hashes = raw.get("hashes")
    if not isinstance(hashes, dict):
        return {}
    return {str(k): str(v) for k, v in hashes.items()}


def load_file_hashes(project_id: str) -> dict[str, str]:
    return _parse_state_file(_state_path(project_id))


def save_file_hashes(project_id: str, state: dict[str, str]) -> None:
    path = _state_path(project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": INGEST_STATE_VERSION, "hashes": state}
    text = json.dumps(payload, indent=2, sort_keys=True)
    tmp_path = path.parent / INGEST_STATE_TMP
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def should_skip_unchanged_file(
    project_id: str | None,
    source_key: str,
    digest: str,
    *,
    clean_first: bool,
    prior_hashes: dict[str, str] | None = None,
) -> bool:
    if clean_first or not project_id:
        return False
    prior = (
        prior_hashes
        if prior_hashes is not None
        else load_file_hashes(project_id)
    )
    return prior.get(source_key) == digest


def record_file_hash(project_id: str | None, source_key: str, digest: str) -> None:
    if not project_id:
        return
    state = load_file_hashes(project_id)
    state[source_key] = digest
    save_file_hashes(project_id, state)


def remove_file_hashes(project_id: str | None, source_keys: set[str]) -> None:
    if not project_id or not source_keys:
        return
    state = load_file_hashes(project_id)
    for key in source_keys:
        state.pop(key, None)
    save_file_hashes(project_id, state)


class FileHashTracker:
    """In-memory ingest_state with a single load and flush per ingest run."""

    def __init__(self, project_id: str | None) -> None:
        self._project_id = project_id
        self._state: dict[str, str] = (
            load_file_hashes(project_id) if project_id else {}
        )
        self._dirty = False

    def should_skip(self, source_key: str, digest: str, *, clean_first: bool) -> bool:
        return should_skip_unchanged_file(
            self._project_id,
            source_key,
            digest,
            clean_first=clean_first,
            prior_hashes=self._state,
        )

    def record(self, source_key: str, digest: str) -> None:
        if not self._project_id:
            return
        self._state[source_key] = digest
        self._dirty = True

    def remove_keys(self, source_keys: set[str]) -> None:
        if not self._project_id or not source_keys:
            return
        for key in source_keys:
            self._state.pop(key, None)
        self._dirty = True

    def flush(self) -> None:
        if not self._project_id or not self._dirty:
            return
        save_file_hashes(self._project_id, self._state)
        self._dirty = False
