"""Shared upload filename validation and staging helpers."""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException, UploadFile

from api.services.upload_validation import magic_byte_mismatch_reason, reject_double_extension_filename
from local_rag.logger import log


def assert_safe_filename(filename: str) -> str:
    """Reject path segments; return a single safe basename for route params."""
    if not filename or filename in {".", ".."} or "/" in filename or "\\" in filename:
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
    if "/" in str(raw_name) or "\\" in str(raw_name):
        return None, raw_name
    safe_name = Path(raw_name).name
    if not safe_name or safe_name in {".", ".."}:
        return None, raw_name
    ext = Path(safe_name).suffix.lower()
    if ext not in supported_extensions:
        return None, raw_name
    double_ext = reject_double_extension_filename(safe_name)
    if double_ext:
        return None, double_ext
    return safe_name, None


def resolve_unique_dest(uploads: Path, safe_name: str) -> Path:
    dest = uploads / safe_name
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    index = 1
    while dest.exists():
        dest = uploads / f"{stem}_{index}{suffix}"
        index += 1
    return dest


async def stage_upload_file(
    upload: UploadFile,
    uploads: Path,
    supported_extensions: set[str],
    *,
    max_bytes: int,
) -> tuple[dict[str, str] | None, str | None]:
    """Stage one upload. Returns (saved_entry, reject_reason)."""
    safe_name, reject_reason = resolve_upload_name(upload.filename, supported_extensions)
    if reject_reason:
        return None, reject_reason
    dest = resolve_unique_dest(uploads, safe_name)
    try:
        content = await upload.read()
    except Exception as exc:
        log.exception("Upload read failed for %s", safe_name)
        raise HTTPException(
            status_code=400,
            detail=f"Failed to read upload {safe_name}: {exc}",
        ) from exc
    if len(content) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        return None, f"{upload.filename} (exceeds {limit_mb} MB limit)"
    ext = Path(safe_name).suffix.lower()
    mismatch = magic_byte_mismatch_reason(content, ext)
    if mismatch:
        return None, f"{upload.filename} ({mismatch})"
    try:
        dest.write_bytes(content)
    except OSError as exc:
        log.exception("Upload write failed for %s", safe_name)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to save {safe_name}: {exc}",
        ) from exc
    log.info("Upload staged: %s (%d bytes)", dest.name, len(content))
    return {"original_filename": upload.filename, "saved_as": dest.name}, None
