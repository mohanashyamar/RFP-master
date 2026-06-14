"""File-backed library design snapshots (append-only, capped per project)."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_rag.design.loader import library_design_path
from local_rag.runtime_config.paths import active_project_root

MAX_SNAPSHOTS_PER_LIBRARY = 50
_SNAPSHOT_DIRNAME = "design.snapshots"
_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _snapshots_dir(project_id: str) -> Path:
    root = active_project_root() / "projects" / project_id / _SNAPSHOT_DIRNAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sanitize_name(name: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", name.strip())[:64]
    return cleaned or "snapshot"


def _snapshot_path(project_id: str, snapshot_id: str) -> Path:
    safe_id = _SAFE_NAME_RE.sub("_", snapshot_id)
    return _snapshots_dir(project_id) / f"{safe_id}.json"


def create_library_design_snapshot(
    project_id: str,
    design: dict[str, Any],
    *,
    name: str,
    design_version: int | None = None,
) -> dict[str, Any]:
    label = _sanitize_name(name)
    stamp = int(time.time() * 1000)
    snapshot_id = f"{stamp}_{label}"
    created_at = datetime.now(timezone.utc).isoformat()
    record = {
        "snapshot_id": snapshot_id,
        "name": label,
        "created_at": created_at,
        "design_version": int(design_version or design.get("design_version") or 0),
        "design": design,
    }
    path = _snapshot_path(project_id, snapshot_id)
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    _prune_old_snapshots(project_id)
    return {
        "snapshot_id": snapshot_id,
        "name": label,
        "created_at": created_at,
        "design_version": record["design_version"],
    }


def list_library_design_snapshots(project_id: str) -> list[dict[str, Any]]:
    directory = _snapshots_dir(project_id)
    items: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(data, dict):
            continue
        items.append({
            "snapshot_id": data.get("snapshot_id") or path.stem,
            "name": data.get("name") or path.stem,
            "created_at": data.get("created_at"),
            "design_version": data.get("design_version"),
        })
    return items[:MAX_SNAPSHOTS_PER_LIBRARY]


def get_library_design_snapshot(project_id: str, snapshot_id: str) -> dict[str, Any] | None:
    path = _snapshot_path(project_id, snapshot_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def auto_snapshot_on_save(project_id: str, design_version: int) -> None:
    """Persist a lightweight auto snapshot after each successful design save."""
    design_path = library_design_path(project_id)
    if not design_path.is_file():
        return
    try:
        import yaml
        raw = yaml.safe_load(design_path.read_text(encoding="utf-8").strip()) or {}
        if not isinstance(raw, dict):
            return
        create_library_design_snapshot(
            project_id,
            raw,
            name=f"auto-v{design_version}",
            design_version=design_version,
        )
    except OSError:
        return


def _prune_old_snapshots(project_id: str) -> None:
    directory = _snapshots_dir(project_id)
    paths = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in paths[MAX_SNAPSHOTS_PER_LIBRARY:]:
        try:
            stale.unlink()
        except OSError:
            continue
