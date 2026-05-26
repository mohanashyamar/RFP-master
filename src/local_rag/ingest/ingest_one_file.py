"""Ingest a single file via the framework ``IngestPipeline`` (CLI helper)."""

from __future__ import annotations

import sys
from pathlib import Path

from local_rag.ingest.pipeline import IngestPipeline
from local_rag.logger import log


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python -m local_rag.ingest.ingest_one_file <path-to-file>")
        return 1
    filepath = Path(sys.argv[1])
    if not filepath.exists():
        raise FileNotFoundError(filepath)
    log.info("Ingesting file via IngestPipeline: %s", filepath)
    result = IngestPipeline.from_env().run([filepath])
    log.info(
        "Finished: +%s -%s unchanged=%s quarantined=%s errors=%s",
        result.added,
        result.deleted,
        result.unchanged,
        result.quarantined,
        len(result.errors),
    )
    if result.errors:
        for err in result.errors:
            log.error("%s", err)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
