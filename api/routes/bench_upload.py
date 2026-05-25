"""Bench playground uploads — delegates to shared upload service."""

from __future__ import annotations

from pathlib import Path

from fastapi import UploadFile

from api.services import upload as upload_svc

_MAX_BENCH_UPLOAD_BYTES = 100 * 1024 * 1024

resolve_upload_name = upload_svc.resolve_upload_name
resolve_unique_dest = upload_svc.resolve_unique_dest


async def stage_upload_file(
    upload: UploadFile,
    uploads: Path,
    supported_extensions: set[str],
) -> tuple[dict[str, str] | None, str | None]:
    return await upload_svc.stage_upload_file(
        upload,
        uploads,
        supported_extensions,
        max_bytes=_MAX_BENCH_UPLOAD_BYTES,
    )
