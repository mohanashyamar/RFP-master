"""Project file preview before ingest."""

from __future__ import annotations

import asyncio
import tempfile
from functools import partial
from pathlib import Path

from fastapi import HTTPException, UploadFile

from api.errors import raise_from_exception

from local_rag.project.preview import preview_file_chunks


async def _write_temp_upload(content: bytes, suffix: str) -> Path:
    def _write() -> Path:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(content)
            return Path(tmp.name)

    return await asyncio.to_thread(_write)


async def preview_upload_file(project_id: str, file: UploadFile) -> dict:
    suffix = Path(file.filename or "sample").suffix
    tmp_path = await _write_temp_upload(await file.read(), suffix)
    try:
        previews = await asyncio.to_thread(
            partial(preview_file_chunks, tmp_path, max_chunks=3),
        )
    except ValueError as exc:
        raise_from_exception(exc, status_code=400, fallback_detail="Request could not be processed.")
    finally:
        await asyncio.to_thread(tmp_path.unlink, True)
    return {"previews": previews, "project_id": project_id}
