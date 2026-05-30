"""Stream upload files to disk without loading entire payload into RAM."""

from __future__ import annotations

from pathlib import Path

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
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as handle:
        while True:
            chunk = await upload.read(_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > _max_upload_bytes():
                handle.close()
                dest.unlink(missing_ok=True)
                raise ValueError(f"File exceeds maximum upload size ({_max_upload_bytes()} bytes).")
            handle.write(chunk)
    return total
