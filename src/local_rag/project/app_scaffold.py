"""Substitute ``__APP_NAME__`` when copying ``templates/app`` into ``apps/<id>/``."""

from __future__ import annotations

from pathlib import Path

APP_PLACEHOLDER = "__APP_NAME__"


def normalize_app_id(name: str) -> str:
    """Folder-safe app id (hyphens → underscores) matching ``export_to_app``."""
    return name.replace("-", "_")


def substitute_app_placeholders(app_root: Path, app_id: str) -> None:
    """Replace ``__APP_NAME__`` in all text files under ``app_root``."""
    token = normalize_app_id(app_id)
    for path in app_root.rglob("*"):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if APP_PLACEHOLDER not in text:
            continue
        path.write_text(text.replace(APP_PLACEHOLDER, token), encoding="utf-8")


def assert_scaffold_fully_substituted(app_root: Path) -> None:
    """Raise if any scaffold placeholder remains (committed or export bug)."""
    leftovers: list[str] = []
    for path in app_root.rglob("*"):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if APP_PLACEHOLDER in text:
            leftovers.append(str(path.relative_to(app_root)))
    if leftovers:
        joined = ", ".join(leftovers)
        raise ValueError(
            f"App scaffold still contains {APP_PLACEHOLDER!r} in: {joined}. "
            "Re-export with export_to_app() or run substitute_app_placeholders()."
        )
