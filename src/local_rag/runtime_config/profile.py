"""Optional deployment profile overlay (Phase 3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def load_deployment_profile(project_root: Path, profile_name: str | None) -> dict[str, str]:
    """Load config/profiles/<name>.yaml string map; empty if missing."""
    if not profile_name or not str(profile_name).strip():
        return {}
    safe = str(profile_name).strip().replace("\\", "").replace("/", "")
    if safe != profile_name.strip():
        return {}
    path = project_root / "config" / "profiles" / f"{safe}.yaml"
    if not path.is_file():
        return {}
    try:
        import yaml
    except ImportError:
        return {}
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        if value is None:
            continue
        out[str(key).upper()] = str(value).strip()
    return out
