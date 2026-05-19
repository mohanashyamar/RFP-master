"""Copy files from a local folder into ingest staging, then run the ingest pipeline."""

from __future__ import annotations

import shutil
from pathlib import Path

from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.logger import log


def stage_folder_to_staging(
    source_dir: Path,
    staging_dir: Path,
    *,
    extensions: frozenset[str] | None = None,
) -> list[Path]:
    """
    Copy supported files from ``source_dir`` into flat ``staging_dir`` (by basename).

    Later files with the same name overwrite earlier copies (last wins).
    """
    source_dir = source_dir.resolve()
    staging_dir = staging_dir.resolve()
    staging_dir.mkdir(parents=True, exist_ok=True)
    allowed = extensions or SUPPORTED_EXTENSIONS
    staged: list[Path] = []
    sources = sorted(
        p for p in source_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in allowed
    )
    for src in sources:
        dest = staging_dir / src.name
        shutil.copy2(src, dest)
        staged.append(dest)
    log.info(f"[connector:folder] staged {len(staged)} file(s) from {source_dir}")
    return staged


def run_local_folder_connector(
    source_dir: Path,
    staging_dir: Path,
    *,
    clean_first: bool = False,
    extensions: frozenset[str] | None = None,
) -> list[Path]:
    """Stage files from ``source_dir`` and ingest via ``IngestPipeline``."""
    staged = stage_folder_to_staging(source_dir, staging_dir, extensions=extensions)
    if not staged:
        log.warning(f"[connector:folder] no supported files under {source_dir}")
        return []
    IngestPipeline.from_env().run(staged, clean_first=clean_first)
    return staged
