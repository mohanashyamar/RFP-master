"""Shared LOCAL_RAG_DEV_MODE detection for API and framework surfaces."""

from __future__ import annotations

import os

_DEV_MODE_VALUES = frozenset({"1", "true", "yes"})


def is_dev_mode() -> bool:
    return os.environ.get("LOCAL_RAG_DEV_MODE", "").strip().lower() in _DEV_MODE_VALUES
