"""Manifest serialization (YAML preferred, JSON fallback)."""

from __future__ import annotations

import json
from typing import Any

from local_rag.project.manifest import ProjectManifest


def loads_manifest(text: str) -> dict[str, Any]:
    from local_rag.project.migrate import migrate_manifest
    stripped = text.strip()
    if not stripped:
        return {}
    try:
        import yaml
        data = yaml.safe_load(stripped)
        if isinstance(data, dict):
            return migrate_manifest(data)
    except Exception:
        pass
    return migrate_manifest(json.loads(stripped))


def dumps_manifest(data: dict[str, Any]) -> str:
    try:
        import yaml
        return yaml.safe_dump(data, default_flow_style=False, sort_keys=False)
    except Exception:
        return json.dumps(data, indent=2)
