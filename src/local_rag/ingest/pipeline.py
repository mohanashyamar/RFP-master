"""
local_rag.ingest.pipeline
-------------------------
Callable ingest API (replaces subprocess-only builds for framework consumers).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from local_rag.core.context import RAGContext
from local_rag.ingest.cancel import IngestCancelToken
from local_rag.ingest.pipeline_scope import ingest_running_scope, resolve_ingest_project_id
from local_rag.ingest.types import IngestResult


@dataclass
class IngestPipeline:
    """Runs the batch ingest pipeline in-process."""

    _ctx: RAGContext | None = None

    @classmethod
    def from_env(cls) -> IngestPipeline:
        from local_rag.core.active_context import get_active_context
        return cls(_ctx=get_active_context())

    @classmethod
    def from_context(cls, ctx: RAGContext) -> IngestPipeline:
        return cls(_ctx=ctx)

    def run(
        self,
        files: Iterable[str | Path],
        *,
        clean_first: bool = False,
        formats: list[str] | None = None,
        on_progress: Callable[[str, int, int], None] | None = None,
        on_note: Callable[[str], None] | None = None,
        sweep_removed_sources: bool = False,
        staging_roots: list[Path] | None = None,
        cancel_token: IngestCancelToken | None = None,
        dry_run: bool = False,
    ) -> IngestResult:
        paths = [str(Path(f).resolve()) for f in files]
        if self._ctx is not None:
            from local_rag.core.config_builder import activate_context_config
            activate_context_config(self._ctx)
        from local_rag.ingest.build_db import build_database

        project_id = resolve_ingest_project_id(self._ctx)
        require_project = project_id is not None
        with ingest_running_scope(project_id, require_project_id=require_project):
            return build_database(
                paths,
                clean_first=clean_first,
                formats=formats,
                ctx=self._ctx,
                on_progress=on_progress,
                on_note=on_note,
                sweep_removed_sources_flag=sweep_removed_sources,
                staging_roots=staging_roots,
                cancel_token=cancel_token,
                dry_run=dry_run,
                config_already_active=True,
                allow_unscoped=not require_project,
            )

    async def run_async(
        self,
        files: Iterable[str | Path],
        *,
        clean_first: bool = False,
        formats: list[str] | None = None,
        on_progress: Callable[[str, int, int], None] | None = None,
        on_note: Callable[[str], None] | None = None,
        sweep_removed_sources: bool = False,
        staging_roots: list[Path] | None = None,
        cancel_token: IngestCancelToken | None = None,
        dry_run: bool = False,
    ) -> IngestResult:
        """Run ingest in a thread pool so async callers do not block the event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.run(
                files,
                clean_first=clean_first,
                formats=formats,
                on_progress=on_progress,
                on_note=on_note,
                sweep_removed_sources=sweep_removed_sources,
                staging_roots=staging_roots,
                cancel_token=cancel_token,
                dry_run=dry_run,
            ),
        )
