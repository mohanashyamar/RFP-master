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


def load_corpus_tags() -> dict[str, str]:
    """Parse ``INGEST_CORPUS_TAGS`` JSON env, e.g. ``{"team":"infosec","doc_year":"2024"}``."""
    raw = os.getenv("INGEST_CORPUS_TAGS", "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in parsed.items():
        name = str(key).strip()
        if name not in ALLOWED_CORPUS_TAG_KEYS:
            continue
        text = str(value).strip()
        if text:
            out[name] = text
    return out


def merge_corpus_tags_into_meta(meta_row: dict, tags: dict[str, str] | None) -> None:
    """Attach allowed tag keys to a Chroma metadata row in place."""
    if not tags:
        return
    for key, value in tags.items():
        if key in ALLOWED_CORPUS_TAG_KEYS and value:
            meta_row[key] = value
