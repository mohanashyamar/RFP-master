"""Ingest connector protocol — stage files, then run ``IngestPipeline``."""

from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.types import IngestResult


class IngestConnector(ABC):
    """Copy or link sources into staging, then ingest via the kernel pipeline."""

    @abstractmethod
    def stage_files(
        self,
        source: Path,
        staging_dir: Path,
        *,
        extensions: frozenset[str] | None = None,
    ) -> tuple[list[Path], list[Path]]:
        """
        Stage sources under ``staging_dir``.

        Returns:
            (staged_file_paths, staging_roots for ``IngestPipeline.run``)
        """

    def run_ingest(
        self,
        source: Path,
        staging_dir: Path,
        *,
        clean_first: bool = False,
        extensions: frozenset[str] | None = None,
        pipeline: IngestPipeline | None = None,
        sweep_removed_sources: bool = True,
        cleanup_staging: bool = True,
    ) -> IngestResult | None:
        """Stage then ingest; returns ``None`` when no files were staged."""
        staged, roots = self.stage_files(source, staging_dir, extensions=extensions)
        if not staged:
            return None
        runner = pipeline or IngestPipeline.from_env()
        try:
            result = runner.run(
                staged,
                clean_first=clean_first,
                staging_roots=roots,
                sweep_removed_sources=sweep_removed_sources,
            )
            return result
        finally:
            if cleanup_staging and staging_dir.is_dir():
                shutil.rmtree(staging_dir, ignore_errors=True)
