"""Copy files from a local folder into ingest staging, then run the ingest pipeline."""

from __future__ import annotations

import shutil
from pathlib import Path

from local_rag.ingest.connectors.base import IngestConnector
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.types import IngestResult
from local_rag.logger import log


class LocalFolderConnector(IngestConnector):
    """Stage a directory tree preserving relative paths."""

    def stage_files(
        self,
        source: Path,
        staging_dir: Path,
        *,
        extensions: frozenset[str] | None = None,
    ) -> tuple[list[Path], list[Path]]:
        source_dir = source.resolve()
        staging_dir = staging_dir.resolve()
        staging_dir.mkdir(parents=True, exist_ok=True)
        allowed = extensions or SUPPORTED_EXTENSIONS
        staged: list[Path] = []
        sources = sorted(
            p for p in source_dir.rglob("*")
            if p.is_file() and p.suffix.lower() in allowed
        )
        for src in sources:
            if src.is_symlink():
                log.warning("[connector:folder] skipped symlink %s", src)
                continue
            resolved = src.resolve()
            try:
                resolved.relative_to(source_dir)
            except ValueError:
                log.warning("[connector:folder] skipped path outside source %s", src)
                continue
            rel = src.relative_to(source_dir)
            dest = staging_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(resolved, dest)
            staged.append(dest)
        log.info("[connector:folder] staged %d file(s) from %s", len(staged), source_dir)
        return staged, [staging_dir]


def stage_folder_to_staging(
    source_dir: Path,
    staging_dir: Path,
    *,
    extensions: frozenset[str] | None = None,
) -> list[Path]:
    """Backward-compatible helper — returns staged paths only."""
    staged, _roots = LocalFolderConnector().stage_files(
        source_dir,
        staging_dir,
        extensions=extensions,
    )
    return staged


def run_local_folder_connector(
    source_dir: Path,
    staging_dir: Path,
    *,
    clean_first: bool = False,
    extensions: frozenset[str] | None = None,
    sweep_removed_sources: bool = True,
    cleanup_staging: bool = True,
) -> IngestResult | None:
    """Stage files from ``source_dir`` and ingest via ``IngestPipeline``."""
    return LocalFolderConnector().run_ingest(
        source_dir,
        staging_dir,
        clean_first=clean_first,
        extensions=extensions,
        sweep_removed_sources=sweep_removed_sources,
        cleanup_staging=cleanup_staging,
    )
