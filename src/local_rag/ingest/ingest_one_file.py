"""Ingest a single file via the framework ``IngestPipeline`` (CLI helper)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from local_rag.ingest.pipeline import IngestPipeline
from local_rag.logger import log
from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.project.context import get_active_project_id, set_active_project_id


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest one file into the active project index.")
    parser.add_argument("filepath", help="Path to the file to ingest")
    parser.add_argument("--org-id", required=True, help="Organization id for tenant-scoped ingest")
    parser.add_argument("--project-id", required=True, help="Project/collection id for scoped ingest")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])
    filepath = Path(args.filepath)
    if not filepath.exists():
        raise FileNotFoundError(filepath)
    prior_project = get_active_project_id()
    org_token = set_active_org_id(str(args.org_id))
    try:
        set_active_project_id(str(args.project_id))
        log.info(
            "Ingesting file via IngestPipeline org=%s project=%s path=%s",
            args.org_id,
            args.project_id,
            filepath,
        )
        result = IngestPipeline.from_env().run([filepath])
    finally:
        set_active_project_id(prior_project)
        reset_active_org_id(org_token)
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
