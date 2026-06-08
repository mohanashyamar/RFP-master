"""Stream upload files to disk without loading entire payload into RAM."""

from __future__ import annotations

from pathlib import Path

from anyio import open_file
from fastapi import UploadFile

from api.upload_limits import MAX_UPLOAD_BYTES

_CHUNK_SIZE = 1024 * 1024


def _max_upload_bytes() -> int:
    import os

    raw = os.environ.get("MAX_UPLOAD_BYTES")
    if raw is not None:
        try:
            return int(raw)
        except ValueError:
            pass
    return MAX_UPLOAD_BYTES


async def write_upload_stream(upload: UploadFile, dest: Path) -> int:
    total = 0
    overflow = False
    dest.parent.mkdir(parents=True, exist_ok=True)
    async with await open_file(dest, "wb") as handle:
        while True:
            chunk = await upload.read(_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > _max_upload_bytes():
                overflow = True
                break
            await handle.write(chunk)
    if overflow:
        dest.unlink(missing_ok=True)
        raise ValueError(f"File exceeds maximum upload size ({_max_upload_bytes()} bytes).")
    return total
