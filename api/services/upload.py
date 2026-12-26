"""Shared upload filename validation and staging helpers."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from fastapi import HTTPException

from api.services.upload_validation import (
    has_control_or_null_chars,
    reject_double_extension_filename,
)

_UNIQUE_DEST_LOCK = threading.Lock()


def assert_safe_filename(filename: str) -> str:
    """Reject path segments and control chars; return a single safe basename for route params."""
    if (
        not filename
        or filename in {".", ".."}
        or "/" in filename
        or "\\" in filename
        or has_control_or_null_chars(filename)
    ):
        raise HTTPException(status_code=400, detail="Invalid filename")
    safe = Path(filename).name
    if safe != filename or safe in {"", ".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename")
    return safe


def resolve_upload_name(
    raw_name: str | None,
    supported_extensions: set[str],
) -> tuple[str | None, str | None]:
    """Return (safe_name, reject_reason). safe_name is set when the upload is accepted."""
    if not raw_name or not str(raw_name).strip():
        return None, "(missing filename)"
    raw_str = str(raw_name)
    if "/" in raw_str or "\\" in raw_str or has_control_or_null_chars(raw_str):
        return None, raw_name
    safe_name = Path(raw_str).name
    if not safe_name or safe_name in {".", ".."}:
        return None, raw_name
    ext = Path(safe_name).suffix.lower()
    if ext not in supported_extensions:
        return None, raw_name
    double_ext = reject_double_extension_filename(safe_name)
    if double_ext:
        return None, double_ext
    return safe_name, None


def _try_reserve_file(candidate: Path) -> bool:
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    try:
        fd = os.open(candidate, flags, 0o600)
        os.close(fd)
        return True
    except FileExistsError:
        return False


def resolve_unique_dest(uploads: Path, safe_name: str) -> Path:
    """Atomically reserve a unique destination path under uploads/ without TOCTOU races."""
    uploads.mkdir(parents=True, exist_ok=True)
    base = uploads.resolve()
    initial = uploads / safe_name
    stem, suffix = initial.stem, initial.suffix
    with _UNIQUE_DEST_LOCK:
        index = 0
        while True:
            candidate = initial if index == 0 else uploads / f"{stem}_{index}{suffix}"
            resolved = candidate.resolve()
            if not resolved.is_relative_to(base):
                raise HTTPException(status_code=400, detail="Invalid upload destination")
            if _try_reserve_file(candidate):
                return candidate
            index += 1
