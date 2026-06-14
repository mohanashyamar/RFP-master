"""Connector path allowlist helpers."""

from __future__ import annotations

import os
from pathlib import Path


def connector_allowed_roots() -> list[Path]:
    raw = os.getenv("CONNECTOR_ALLOWED_ROOTS", "").strip()
    if not raw:
        return []
    return [Path(p.strip()).resolve() for p in raw.split(os.pathsep) if p.strip()]


def path_under_connector_root(path: Path) -> bool:
    resolved = path.resolve()
    for root in connector_allowed_roots():
        try:
            resolved.relative_to(root)
            return True
        except ValueError:
            continue
    return False
