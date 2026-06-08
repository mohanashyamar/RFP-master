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


def _skip_reason_for_source_path(
    path: Path,
    exts_to_scan: set[str],
    seen_resolved: set[str],
) -> str | None:
    if not path.exists():
        return f"skipped:missing:{path.name}"
    if not path.is_file():
        return f"skipped:not_a_file:{path}"
    if path.suffix.lower() not in exts_to_scan:
        return f"skipped:unsupported_extension:{path.name}"
    try:
        if path.stat().st_size == 0:
            return f"skipped:empty:{path.name}"
    except OSError as exc:
        return f"skipped:unreadable:{path.name} ({exc})"
    size_err = check_file_size_limit(path)
    if size_err:
        return size_err
    resolved_key = str(path.resolve())
    if resolved_key in seen_resolved:
        return f"skipped:duplicate_path:{path.name}"
    seen_resolved.add(resolved_key)
    return None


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
        source_path = Path(path)
        skip_reason = _skip_reason_for_source_path(source_path, exts_to_scan, seen_resolved)
        if skip_reason:
            skipped.append(skip_reason)
            continue
        if source_path.is_symlink():
            log.warning("Ingesting symlink (resolved target): %s -> %s", source_path, source_path.resolve())
        accepted.append(source_path)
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
