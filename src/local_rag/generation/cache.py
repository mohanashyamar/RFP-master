"""Process-level cache for GenerationPipeline instances."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections import OrderedDict
from typing import Any

from local_rag.core.context import RAGContext
from local_rag.generation.pipeline import GenerationPipeline

_CACHE_MAX_SIZE = max(1, int(os.environ.get("GENERATION_PIPELINE_CACHE_MAX_SIZE", "32")))
_pipeline_cache: OrderedDict[tuple[str, str, str, str], GenerationPipeline] = OrderedDict()
_pipeline_cache_lock = threading.RLock()


def _org_prompt_digest(org_id: str) -> str:
    oid = org_id.strip()
    if not oid:
        try:
            from local_rag.org.context import get_active_org_id

            oid = (get_active_org_id() or "").strip()
        except Exception:
            oid = ""
    if not oid:
        return ""
    try:
        from local_rag.db.org_prompt_config_store import get_org_prompt_config

        cfg = get_org_prompt_config(oid)
        if cfg is None:
            return ""
        if hasattr(cfg, "to_dict"):
            payload = cfg.to_dict()
        elif hasattr(cfg, "__dict__"):
            payload = dict(vars(cfg))
        else:
            payload = repr(cfg)
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()[:12]
    except Exception:
        return ""


def _cache_key(manifest: dict[str, Any]) -> tuple[str, str, str, str]:
    project_id = str(manifest.get("project_id", ""))
    generation = manifest.get("generation") if isinstance(manifest.get("generation"), dict) else {}
    template_id = str((generation or {}).get("template_id", "general-qa"))
    org_id = str(manifest.get("org_id", "") or "")
    org_digest = _org_prompt_digest(org_id)
    digest = hashlib.sha256(
        json.dumps({"generation": generation or {}, "org_prompt": org_digest}, sort_keys=True, default=str).encode("utf-8"),
    ).hexdigest()[:16]
    return project_id, template_id, org_id, digest


def _cache_put(key: tuple[str, str], pipeline: GenerationPipeline) -> None:
    if key in _pipeline_cache:
        _pipeline_cache.move_to_end(key)
    _pipeline_cache[key] = pipeline
    while len(_pipeline_cache) > _CACHE_MAX_SIZE:
        _pipeline_cache.popitem(last=False)


def get_cached_generation_pipeline(
    manifest: dict[str, Any] | None,
    *,
    ctx: RAGContext | None = None,
) -> GenerationPipeline:
    """Return a cached pipeline keyed by ``(project_id, template_id)``."""
    raw = manifest or {}
    key = _cache_key(raw)
    with _pipeline_cache_lock:
        cached = _pipeline_cache.get(key)
        if cached is not None:
            _pipeline_cache.move_to_end(key)
            return cached
        pipeline = GenerationPipeline(raw, ctx=ctx)
        _cache_put(key, pipeline)
        return pipeline


def invalidate_generation_pipeline_cache(
    *,
    project_id: str | None = None,
    template_id: str | None = None,
) -> None:
    """Drop cached pipelines (all, or one project/template pair)."""
    with _pipeline_cache_lock:
        if project_id is None and template_id is None:
            _pipeline_cache.clear()
            return
        keys = [
            key
            for key in _pipeline_cache
            if (project_id is None or key[0] == project_id)
            and (template_id is None or key[1] == template_id)
        ]
        for key in keys:
            _pipeline_cache.pop(key, None)
