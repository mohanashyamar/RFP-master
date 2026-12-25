"""Optional flat corpus tags applied to every chunk at ingest (Chroma metadata)."""

from __future__ import annotations

import json
import os
from typing import Final

ALLOWED_CORPUS_TAG_KEYS: Final[frozenset[str]] = frozenset({
    "team",
    "doc_year",
    "corpus_type",
    "business_unit",
})


def _tag_keys_from_allowed_list(allowed: object) -> set[str]:
    if not isinstance(allowed, list):
        return set()
    return {str(k).strip() for k in allowed if str(k).strip()}


def _tag_keys_from_corpus(corpus: object) -> set[str]:
    if not isinstance(corpus, dict):
        return set()
    return _tag_keys_from_allowed_list(corpus.get("allowed_tags"))


def _tag_keys_from_manifest_dict(manifest: dict) -> set[str]:
    return _tag_keys_from_corpus(manifest.get("corpus") or {})


def _tag_keys_from_active_manifest() -> set[str]:
    try:
        from local_rag.runtime_config.state import get_request_manifest

        active = get_request_manifest()
        if active is None:
            return set()
        if hasattr(active, "corpus"):
            corpus = active.corpus or {}
        elif isinstance(active, dict):
            corpus = active.get("corpus") or {}
        else:
            corpus = {}
        return _tag_keys_from_corpus(corpus)
    except Exception:
        return set()


def allowed_tag_keys_for_ingest() -> frozenset[str]:
    """Built-in plus manifest ``corpus.allowed_tags`` for the active ingest scope."""
    return resolve_allowed_corpus_tag_keys()


def resolve_allowed_corpus_tag_keys(manifest: dict | None = None) -> frozenset[str]:
    """Built-in keys plus optional ``corpus.allowed_tags`` from project manifest."""
    extra: set[str] = set()
    if isinstance(manifest, dict):
        extra |= _tag_keys_from_manifest_dict(manifest)
    if manifest is None:
        extra |= _tag_keys_from_active_manifest()
    return frozenset(ALLOWED_CORPUS_TAG_KEYS | extra)


def parse_corpus_tags_json(
    raw: str,
    *,
    allowed_keys: frozenset[str] | None = None,
) -> dict[str, str]:
    """Parse ``INGEST_CORPUS_TAGS`` JSON, e.g. ``{"team":"infosec","doc_year":"2024"}``."""
    text = raw.strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    keys = allowed_keys or ALLOWED_CORPUS_TAG_KEYS
    out: dict[str, str] = {}
    for key, value in parsed.items():
        name = str(key).strip()
        if name not in keys:
            continue
        tag_value = str(value).strip()
        if tag_value:
            out[name] = tag_value
    return out


def _filter_tags_by_allowed(tags: dict[str, str], allowed_keys: frozenset[str]) -> dict[str, str]:
    return {
        key: value
        for key, value in tags.items()
        if key in allowed_keys and value
    }


def load_corpus_tags() -> dict[str, str]:
    """Load corpus tags from scoped snapshot / active RAGConfig, else INGEST_CORPUS_TAGS env."""
    allowed_keys = allowed_tag_keys_for_ingest()
    try:
        from local_rag.runtime_config.snapshot import get_scoped_request_snapshot

        snap = get_scoped_request_snapshot()
        if snap is not None:
            return parse_corpus_tags_json(
                snap.get("INGEST_CORPUS_TAGS", ""),
                allowed_keys=allowed_keys,
            )
    except Exception:
        pass
    try:
        from local_rag.core.config_builder import peek_active_rag_config, peek_scoped_rag_config

        scoped_cfg = peek_scoped_rag_config()
        if scoped_cfg is not None:
            return _filter_tags_by_allowed(dict(scoped_cfg.ingest.corpus_tags), allowed_keys)
        cfg = peek_active_rag_config()
        if cfg is not None and cfg.ingest.corpus_tags:
            return _filter_tags_by_allowed(dict(cfg.ingest.corpus_tags), allowed_keys)
    except Exception:
        pass
    return parse_corpus_tags_json(
        os.getenv("INGEST_CORPUS_TAGS", ""),
        allowed_keys=allowed_keys,
    )


def merge_corpus_tags_into_meta(
    meta_row: dict,
    tags: dict[str, str] | None,
    *,
    allowed_keys: frozenset[str] | None = None,
) -> None:
    """Attach allowed tag keys to a Chroma metadata row in place."""
    if not tags:
        return
    keys = allowed_keys or ALLOWED_CORPUS_TAG_KEYS
    for key, value in tags.items():
        if key in keys and value:
            meta_row[key] = value
