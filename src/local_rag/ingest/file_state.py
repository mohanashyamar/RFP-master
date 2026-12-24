"""Per-project file-hash state for file-level ingest skip."""

from __future__ import annotations

import json
import os
from pathlib import Path

from local_rag.ingest.ingest_config_fingerprint import ingest_config_fingerprint
from local_rag.logger import log

INGEST_STATE_FILENAME = "ingest_state.json"
INGEST_STATE_TMP = "ingest_state.json.tmp"
INGEST_STATE_VERSION = 3


def _legacy_state_path(project_id: str) -> Path:
    from local_rag.project.loader import project_dir

    return project_dir(project_id) / INGEST_STATE_FILENAME


def ingest_state_path(
    project_id: str,
    *,
    org_id: str | None = None,
    allow_legacy: bool = False,
) -> Path:
    """Return on-disk path for ingest hash state (org-scoped when ``org_id`` is set)."""
    if org_id:
        from local_rag.org.storage import org_workspace_dir

        return org_workspace_dir(org_id) / "ingest_state" / f"{project_id}.json"
    if allow_legacy:
        return _legacy_state_path(project_id)
    from local_rag.org.isolation import OrgIsolationError

    raise OrgIsolationError("org_id is required for ingest_state persistence")


def resolve_ingest_state_org_id(project_id: str | None) -> str:
    """Resolve organization for org-scoped ``ingest_state`` paths.

    Raises :class:`~local_rag.org.isolation.OrgIsolationError` when the
    collection is not linked to a workspace org. That is intentional: product
    ingest always calls ``prepare_ingest_org_context()`` first, which requires
    org context. Legacy ``projects/{id}/ingest_state.json`` is only read via
    ``load_file_hashes`` migration when an explicit ``org_id`` is supplied.

    Not related to the removed ``SMARTD_BENCH_INGEST`` env or Studio bench UI.
    """
    if not project_id:
        from local_rag.org.isolation import OrgIsolationError

        raise OrgIsolationError("project_id is required for ingest_state org resolution")
    from local_rag.org.storage import require_project_org_id

    return require_project_org_id(project_id)


def _parse_hashes(raw: dict) -> dict[str, str]:
    hashes = raw.get("hashes")
    if not isinstance(hashes, dict):
        return {}
    return {str(k): str(v) for k, v in hashes.items()}


def _read_state_payload(path: Path) -> tuple[dict[str, str], str | None]:
    if not path.is_file():
        return {}, None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}, None
    if not isinstance(raw, dict):
        return {}, None
    version = raw.get("version", 1)
    if version != INGEST_STATE_VERSION:
        return {}, None
    stored_fp = raw.get("ingest_config_fingerprint")
    fingerprint = str(stored_fp) if stored_fp else None
    return _parse_hashes(raw), fingerprint


def _write_state_file(path: Path, state: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": INGEST_STATE_VERSION,
        "ingest_config_fingerprint": ingest_config_fingerprint(),
        "hashes": state,
    }
    text = json.dumps(payload, indent=2, sort_keys=True)
    tmp_path = path.parent / INGEST_STATE_TMP
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def _load_hashes_if_fingerprint_matches(path: Path) -> dict[str, str]:
    hashes, stored_fp = _read_state_payload(path)
    if not hashes:
        return {}
    current_fp = ingest_config_fingerprint()
    if stored_fp != current_fp:
        log.info(
            "ingest_state skip cache ignored for %s (ingest config changed)",
            path,
        )
        return {}
    return hashes


def stored_ingest_config_fingerprint(
    project_id: str,
    *,
    org_id: str | None = None,
) -> str:
    """Return the ingest fingerprint saved with the project's file-hash state."""
    if not org_id:
        return ""
    path = ingest_state_path(project_id, org_id=org_id)
    _hashes, fingerprint = _read_state_payload(path)
    return fingerprint or ""


def load_file_hashes(
    project_id: str,
    *,
    org_id: str | None = None,
    allow_legacy: bool = False,
) -> dict[str, str]:
    path = ingest_state_path(project_id, org_id=org_id, allow_legacy=allow_legacy)
    state = _load_hashes_if_fingerprint_matches(path)
    if state or org_id is None:
        return state
    legacy_path = _legacy_state_path(project_id)
    legacy_state = _load_hashes_if_fingerprint_matches(legacy_path)
    if legacy_state:
        log.debug(
            "Migrating legacy ingest_state from %s to %s",
            legacy_path,
            path,
        )
        _write_state_file(path, legacy_state)
        return legacy_state
    return {}


def save_file_hashes(
    project_id: str,
    state: dict[str, str],
    *,
    org_id: str | None = None,
    allow_legacy: bool = False,
) -> None:
    path = ingest_state_path(project_id, org_id=org_id, allow_legacy=allow_legacy)
    _write_state_file(path, state)


def should_skip_unchanged_file(
    project_id: str | None,
    source_key: str,
    digest: str,
    *,
    org_id: str | None = None,
    allow_legacy: bool = False,
    clean_first: bool,
    prior_hashes: dict[str, str] | None = None,
) -> bool:
    if clean_first or not project_id:
        return False
    prior = (
        prior_hashes
        if prior_hashes is not None
        else load_file_hashes(project_id, org_id=org_id, allow_legacy=allow_legacy)
    )
    return prior.get(source_key) == digest


def record_file_hash(
    project_id: str | None,
    source_key: str,
    digest: str,
    *,
    org_id: str | None = None,
    allow_legacy: bool = False,
) -> None:
    if not project_id:
        return
    state = load_file_hashes(project_id, org_id=org_id, allow_legacy=allow_legacy)
    state[source_key] = digest
    save_file_hashes(project_id, state, org_id=org_id, allow_legacy=allow_legacy)


def remove_file_hashes(
    project_id: str | None,
    source_keys: set[str],
    *,
    org_id: str | None = None,
    allow_legacy: bool = False,
) -> None:
    if not project_id or not source_keys:
        return
    state = load_file_hashes(project_id, org_id=org_id, allow_legacy=allow_legacy)
    for key in source_keys:
        state.pop(key, None)
    save_file_hashes(project_id, state, org_id=org_id, allow_legacy=allow_legacy)


class FileHashTracker:
    """In-memory ingest_state with a single load and flush per ingest run."""

    def __init__(
        self,
        project_id: str | None,
        *,
        org_id: str | None = None,
        allow_legacy: bool = False,
    ) -> None:
        self._project_id = project_id
        self._org_id = org_id
        self._allow_legacy = allow_legacy
        self._state: dict[str, str] = (
            load_file_hashes(project_id, org_id=org_id, allow_legacy=allow_legacy)
            if project_id
            else {}
        )
        self._dirty = False

    @property
    def project_id(self) -> str | None:
        return self._project_id

    @property
    def org_id(self) -> str | None:
        return self._org_id

    def should_skip(self, source_key: str, digest: str, *, clean_first: bool) -> bool:
        return should_skip_unchanged_file(
            self._project_id,
            source_key,
            digest,
            org_id=self._org_id,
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
        save_file_hashes(
            self._project_id,
            self._state,
            org_id=self._org_id,
            allow_legacy=self._allow_legacy,
        )
        self._dirty = False
