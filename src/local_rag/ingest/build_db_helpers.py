"""Banner and source-file helpers for build_database."""

from __future__ import annotations

from pathlib import Path

from local_rag.ingest.corpus_tags import load_corpus_tags
from local_rag.ingest.limits import check_file_size_limit
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.ingest.types import IngestResult
from local_rag.logger import log


def log_ingest_banner(
    *,
    clean_first: bool,
    allowed_exts: set[str] | None,
    project_id: str | None = None,
) -> None:
    from local_rag.ingest.pipeline_log import log_ingest_pipeline_start
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    corpus_tags = load_corpus_tags()
    if corpus_tags and not cfg.ingest.corpus_tags:
        log.info(
            "  Corpus tags (env)  : %s",
            ", ".join(f"{k}={v}" for k, v in corpus_tags.items()),
        )
    log_ingest_pipeline_start(
        cfg,
        clean_first=clean_first,
        allowed_exts=allowed_exts,
        project_id=project_id,
    )


def collect_source_files(
    file_paths: list[str],
    allowed_exts: set[str] | None,
) -> list[Path]:
    files, _skipped = collect_source_files_with_skips(file_paths, allowed_exts)
    return files


def collect_source_files_with_skips(
    file_paths: list[str],
    allowed_exts: set[str] | None,
) -> tuple[list[Path], list[str]]:
    """Return ingestable files and human-readable skip reasons for filtered paths."""
    exts_to_scan = allowed_exts or SUPPORTED_EXTENSIONS
    accepted: list[Path] = []
    skipped: list[str] = []
    seen_resolved: set[str] = set()
    for path in file_paths:
        p = Path(path)
        if not p.exists():
            skipped.append(f"skipped:missing:{p.name}")
            continue
        if not p.is_file():
            skipped.append(f"skipped:not_a_file:{p}")
            continue
        if p.suffix.lower() not in exts_to_scan:
            skipped.append(f"skipped:unsupported_extension:{p.name}")
            continue
        try:
            if p.stat().st_size == 0:
                skipped.append(f"skipped:empty:{p.name}")
                continue
        except OSError as exc:
            skipped.append(f"skipped:unreadable:{p.name} ({exc})")
            continue
        size_err = check_file_size_limit(p)
        if size_err:
            skipped.append(size_err)
            continue
        resolved_key = str(p.resolve())
        if resolved_key in seen_resolved:
            skipped.append(f"skipped:duplicate_path:{p.name}")
            continue
        seen_resolved.add(resolved_key)
        if p.is_symlink():
            log.warning("Ingesting symlink (resolved target): %s -> %s", p, p.resolve())
        accepted.append(p)
    return accepted, skipped


def empty_ingest_result(*, elapsed_ms: float) -> IngestResult:
    return IngestResult(
        added=0,
        deleted=0,
        unchanged=0,
        quarantined=0,
        errors=[],
        elapsed_ms=elapsed_ms,
    )
