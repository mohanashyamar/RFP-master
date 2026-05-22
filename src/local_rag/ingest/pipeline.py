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
    ) -> IngestResult:
        paths = [str(Path(f).resolve()) for f in files]
        if self._ctx is not None:
            from local_rag.core.config_builder import activate_context_config
            activate_context_config(self._ctx)
        from local_rag.ingest.build_db import build_database

        return build_database(
            paths,
            clean_first=clean_first,
            formats=formats,
            ctx=self._ctx,
            on_progress=on_progress,
        )

    async def run_async(
        self,
        files: Iterable[str | Path],
        *,
        clean_first: bool = False,
        formats: list[str] | None = None,
        on_progress: Callable[[str, int, int], None] | None = None,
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
            ),
        )
