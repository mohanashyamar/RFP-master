"""Track ingest config fingerprint changes that require re-index."""

from __future__ import annotations

import os

from local_rag.logger import log

_REINDEX_PREFIX = "ingest:reindex_required:"


def _redis_client():
    import redis

    url = os.getenv("REDIS_URL", "redis://localhost:6379/0").strip()
    return redis.from_url(url, decode_responses=True)


def _redis_available() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip())


def _flag_key(project_id: str) -> str:
    return f"{_REINDEX_PREFIX}{(project_id or '').strip()}"


def mark_reindex_required(project_id: str, *, reason: str, fingerprint: str) -> None:
    pid = (project_id or "").strip()
    if not pid:
        return
    if _redis_available():
        client = _redis_client()
        client.set(
            _flag_key(pid),
            f"{fingerprint}:{reason}",
            ex=int(os.getenv("INGEST_REINDEX_FLAG_TTL_SECONDS", str(30 * 86400))),
        )
    log.info("Re-index required flagged project_id=%s reason=%s fingerprint=%s", pid, reason, fingerprint)


def clear_reindex_required(project_id: str) -> None:
    pid = (project_id or "").strip()
    if not pid or not _redis_available():
        return
    client = _redis_client()
    client.delete(_flag_key(pid))


def is_reindex_required(project_id: str) -> bool:
    pid = (project_id or "").strip()
    if not pid or not _redis_available():
        return False
    client = _redis_client()
    return bool(client.exists(_flag_key(pid)))


def evaluate_reindex_after_design_save(project_id: str) -> None:
    """Compare stored fingerprint with current config; flag project when changed."""
    from local_rag.ingest.ingest_config_fingerprint import ingest_config_fingerprint
    from local_rag.project.loader import load_manifest

    manifest = load_manifest(project_id)
    if manifest is None:
        return
    current = ingest_config_fingerprint()
    prior = ""
    if hasattr(manifest, "to_dict"):
        prior = str((manifest.to_dict().get("ingest") or {}).get("config_fingerprint") or "")
    if not prior:
        from local_rag.ingest.file_state import stored_ingest_config_fingerprint
        from local_rag.org.storage import resolve_project_org_context

        org_id, _node_id = resolve_project_org_context(project_id)
        prior = stored_ingest_config_fingerprint(project_id, org_id=org_id)
    if prior and prior != current:
        mark_reindex_required(project_id, reason="ingest_config_changed", fingerprint=current)
