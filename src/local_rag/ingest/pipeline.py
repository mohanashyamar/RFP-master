"""
local_rag.ingest.pipeline
-------------------------
Callable ingest API (replaces subprocess-only builds for framework consumers).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass
class IngestPipeline:
    """Runs the batch ingest pipeline in-process."""

    @classmethod
    def from_env(cls) -> IngestPipeline:
        return cls()

    def run(
        self,
        files: Iterable[str | Path],
        *,
        clean_first: bool = False,
        formats: list[str] | None = None,
    ) -> None:
        paths = [str(Path(f).resolve()) for f in files]
        os.environ["INGEST_FILES"] = ",".join(paths)
        os.environ["INGEST_CLEAN_FIRST"] = "true" if clean_first else "false"
        if formats:
            os.environ["INGEST_FORMATS"] = ",".join(formats)
        else:
            os.environ.pop("INGEST_FORMATS", None)
        from local_rag.ingest.build_db import build_database

        build_database()
