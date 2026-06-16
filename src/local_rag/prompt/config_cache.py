"""Tiered L1 + Redis cache for resolved prompt configuration."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from typing import Any

from local_rag.logger import log
from local_rag.prompt.types import ResolvedPromptBundle

_L1: dict[str, tuple[float, ResolvedPromptBundle]] = {}
_L1_LOCK = threading.Lock()
_L1_MAXSIZE = 256
_L1_TTL_SEC = 60.0


def _cache_enabled() -> bool:
    raw = os.getenv("PROMPT_CONFIG_CACHE_ENABLED", "true").strip().lower()
    return raw not in {"0", "false", "no"}


def _redis_ttl() -> int:
    raw = os.getenv("PROMPT_CONFIG_REDIS_TTL", "300").strip()
    try:
        return max(30, int(raw))
    except ValueError:
        return 300


def _l1_get(key: str) -> ResolvedPromptBundle | None:
    now = time.monotonic()
    with _L1_LOCK:
        entry = _L1.get(key)
        if entry is None:
            return None
        expires_at, bundle = entry
        if expires_at <= now:
            _L1.pop(key, None)
            return None
        return bundle


def _l1_set(key: str, bundle: ResolvedPromptBundle) -> None:
    now = time.monotonic()
    with _L1_LOCK:
        if len(_L1) >= _L1_MAXSIZE and key not in _L1:
            oldest_key = min(_L1, key=lambda k: _L1[k][0])
            _L1.pop(oldest_key, None)
        _L1[key] = (now + _L1_TTL_SEC, bundle)


def _l1_clear() -> None:
    with _L1_LOCK:
        _L1.clear()


def _manifest_fingerprint(manifest: dict[str, Any] | None, project_id: str | None) -> str:
    pid = (project_id or "").strip()
    gen = dict((manifest or {}).get("generation") or {})
    if pid and not gen:
        try:
            from local_rag.project.loader import load_manifest

            loaded = load_manifest(pid)
            if loaded is not None:
                gen = dict(loaded.generation or {})
        except Exception:
            gen = {}
    blob = json.dumps(gen, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _fingerprint(
    *,
    org_id: str | None,
    project_id: str | None,
    manifest: dict[str, Any] | None,
) -> str:
    oid = (org_id or "").strip() or "_"
    pid = (project_id or "").strip() or "_"
    org_stamp = ""
    collection_stamp = ""
    if oid != "_":
        try:
            from local_rag.db.org_prompt_config_store import get_org_prompt_config
            from local_rag.db.org_collection_prompts_store import max_collection_prompts_updated_at

            row = get_org_prompt_config(oid)
            if row is not None and row.updated_at is not None:
                org_stamp = row.updated_at.isoformat()
            max_updated = max_collection_prompts_updated_at(oid)
            if max_updated is not None:
                collection_stamp = max_updated.isoformat()
        except Exception:
            pass
    manifest_hash = _manifest_fingerprint(manifest, project_id)
    raw = f"{oid}:{pid}:{org_stamp}:{collection_stamp}:{manifest_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _redis_key(fingerprint: str) -> str:
    return f"prompt:resolved:{fingerprint}"


def _redis_get(fingerprint: str) -> ResolvedPromptBundle | None:
    from local_rag.db.redis_client import get_redis_client

    client = get_redis_client()
    if client is None:
        return None
    try:
        raw = client.get(_redis_key(fingerprint))
        if not raw:
            return None
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return None
        return ResolvedPromptBundle.from_cache_dict(parsed)
    except Exception as exc:
        log.warning("[prompt_cache] redis get failed: %s", exc)
        return None


def _redis_set(fingerprint: str, bundle: ResolvedPromptBundle) -> None:
    from local_rag.db.redis_client import get_redis_client

    client = get_redis_client()
    if client is None:
        return
    try:
        client.setex(_redis_key(fingerprint), _redis_ttl(), json.dumps(bundle.to_cache_dict()))
    except Exception as exc:
        log.warning("[prompt_cache] redis set failed: %s", exc)


def get_resolved_prompt_config(
    *,
    org_id: str | None = None,
    project_id: str | None = None,
    manifest: dict[str, Any] | None = None,
) -> ResolvedPromptBundle:
    from local_rag.prompt.resolve import resolve_prompt_config_uncached

    if not _cache_enabled():
        return resolve_prompt_config_uncached(
            org_id=org_id,
            project_id=project_id,
            manifest=manifest,
        )
    fingerprint = _fingerprint(org_id=org_id, project_id=project_id, manifest=manifest)
    cached = _l1_get(fingerprint)
    if cached is not None:
        return cached
    redis_hit = _redis_get(fingerprint)
    if redis_hit is not None:
        _l1_set(fingerprint, redis_hit)
        return redis_hit
    resolved = resolve_prompt_config_uncached(
        org_id=org_id,
        project_id=project_id,
        manifest=manifest,
    )
    _l1_set(fingerprint, resolved)
    _redis_set(fingerprint, resolved)
    return resolved


def invalidate_prompt_config_cache(
    org_id: str | None = None,
    project_id: str | None = None,
) -> None:
    _l1_clear()
    from local_rag.db.redis_client import get_redis_client

    client = get_redis_client()
    if client is None:
        return
    try:
        for key in client.scan_iter(match="prompt:resolved:*", count=200):
            client.delete(key)
    except Exception as exc:
        log.warning("[prompt_cache] redis invalidate failed: %s", exc)
    _ = (org_id, project_id)
