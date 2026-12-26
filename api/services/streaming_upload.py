"""Stream upload files to disk atomically without loading entire payload into RAM."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from pathlib import Path

import anyio
from anyio import open_file
from fastapi import UploadFile

from api.upload_limits import MAX_UPLOAD_BYTES
from local_rag.logger import log

_CHUNK_SIZE = 1024 * 1024


class UploadTooLargeError(ValueError):
    """Raised when a streamed upload exceeds the configured file size limit."""


def _max_upload_bytes(max_bytes: int | None = None) -> int:
    raw = os.environ.get("MAX_UPLOAD_BYTES", "").strip()
    env_limit = int(raw) if raw else MAX_UPLOAD_BYTES
    if max_bytes is not None and max_bytes > 0:
        return min(env_limit, int(max_bytes))
    return env_limit


def _temp_upload_path(dest: Path) -> Path:
    return dest.parent / f".{dest.name}.{uuid.uuid4().hex}.tmp"


async def write_upload_stream(
    upload: UploadFile,
    dest: Path,
    *,
    max_bytes: int | None = None,
    on_before_commit: Callable[[int, Callable[[], None]], None] | None = None,
) -> int:
    """Stream upload to a unique sibling temp file, validate off-loop, and atomically swap."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _temp_upload_path(dest)
    try:
        total = await _write_stream_to_disk(
            upload,
            tmp_path,
            max_bytes=max_bytes,
            display_name=dest.name,
        )
        await anyio.to_thread.run_sync(
            lambda: _validate_uploaded_file(
                tmp_path,
                total_bytes=total,
                original_name=dest.name,
                original_suffix=dest.suffix.lower(),
            ),
        )
        if on_before_commit is not None:
            await anyio.to_thread.run_sync(lambda: _commit_with_hook(tmp_path, dest, total, on_before_commit))
        else:
            os.replace(tmp_path, dest)
        return total
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _commit_with_hook(
    tmp_path: Path,
    dest: Path,
    total: int,
    on_before_commit: Callable[[int, Callable[[], None]], None],
) -> None:
    on_before_commit(total, lambda: os.replace(tmp_path, dest))


async def _write_stream_to_disk(
    upload: UploadFile,
    target: Path,
    *,
    max_bytes: int | None = None,
    display_name: str | None = None,
) -> int:
    total = 0
    overflow = False
    limit = _max_upload_bytes(max_bytes)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        async with await open_file(target, "wb") as handle:
            while True:
                chunk = await upload.read(_CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    overflow = True
                    break
                await handle.write(chunk)
            await handle.flush()
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if overflow:
        target.unlink(missing_ok=True)
        log.warning(
            "Upload rejected: file exceeds size limit file=%s limit=%d",
            display_name or target.name,
            limit,
        )
        raise UploadTooLargeError(f"File exceeds maximum upload size ({limit} bytes).")
    return total


def _validate_uploaded_file(
    target: Path,
    *,
    total_bytes: int | None = None,
    original_name: str | None = None,
    original_suffix: str | None = None,
) -> None:
    from api.services.upload_validation import (
        magic_byte_mismatch_reason,
        reject_double_extension_filename,
        text_binary_payload_reason,
        validate_archive_safety,
    )

    name = original_name or target.name
    suffix = (original_suffix if original_suffix is not None else target.suffix).lower()
    reject_reason = reject_double_extension_filename(name)
    if reject_reason:
        target.unlink(missing_ok=True)
        raise ValueError(reject_reason)
    size = total_bytes if total_bytes is not None else target.stat().st_size
    if size <= 0:
        target.unlink(missing_ok=True)
        raise ValueError(f"{name} (empty file)")
    with target.open("rb") as fh:
        head = fh.read(16)
    mismatch = magic_byte_mismatch_reason(head, suffix)
    if mismatch:
        target.unlink(missing_ok=True)
        raise ValueError(mismatch)
    binary_err = text_binary_payload_reason(target, extension=suffix)
    if binary_err:
        target.unlink(missing_ok=True)
        raise ValueError(f"{name} ({binary_err})")
    archive_err = validate_archive_safety(target, extension=suffix)
    if archive_err:
        target.unlink(missing_ok=True)
        raise ValueError(f"{name} ({archive_err})")
