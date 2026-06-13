"""Stream upload files to disk without loading entire payload into RAM."""

from __future__ import annotations

from pathlib import Path

from anyio import open_file
from fastapi import UploadFile

from api.upload_limits import MAX_UPLOAD_BYTES
from local_rag.logger import log

_CHUNK_SIZE = 1024 * 1024


def _max_upload_bytes() -> int:
    return MAX_UPLOAD_BYTES


async def write_upload_stream(upload: UploadFile, dest: Path) -> int:
    total = await _write_stream_to_disk(upload, dest)
    _validate_uploaded_file(dest)
    return total


async def _write_stream_to_disk(upload: UploadFile, dest: Path) -> int:
    total = 0
    overflow = False
    dest.parent.mkdir(parents=True, exist_ok=True)
    async with await open_file(dest, "wb") as handle:
        while True:
            chunk = await upload.read(_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                overflow = True
                break
            await handle.write(chunk)
    if overflow:
        dest.unlink(missing_ok=True)
        log.warning("Upload rejected: file exceeds size limit file=%s limit=%d", dest.name, MAX_UPLOAD_BYTES)
        raise ValueError(f"File exceeds maximum upload size ({MAX_UPLOAD_BYTES} bytes).")
    return total


def _validate_uploaded_file(dest: Path) -> None:
    from api.services.upload_validation import magic_byte_mismatch_reason, reject_double_extension_filename

    reject_reason = reject_double_extension_filename(dest.name)
    if reject_reason:
        dest.unlink(missing_ok=True)
        raise ValueError(reject_reason)
    head = dest.read_bytes()[:16]
    mismatch = magic_byte_mismatch_reason(head, dest.suffix.lower())
    if mismatch:
        dest.unlink(missing_ok=True)
        raise ValueError(mismatch)
