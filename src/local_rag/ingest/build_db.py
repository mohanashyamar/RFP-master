"""

build_db.py

-----------

Document ingestion orchestrator: parse → chunk → embed → persist (ChromaDB + BM25).

"""



from __future__ import annotations



import time

from collections.abc import Callable

from pathlib import Path



from local_rag.ingest.build_db_flow import (
    IngestPipelineOptions,
    execute_ingest_pipeline,
    ingest_result_for_setup_errors,
    ingest_result_if_no_files,
)

from local_rag.ingest.build_db_helpers import (

    collect_source_files_with_skips,

    log_ingest_banner,

)


from local_rag.ingest.cancel import IngestCancelToken

from local_rag.ingest.chunking import parse_file_chunks_with_quarantine, process_file_chunks

from local_rag.ingest.pipeline_scope import resolve_ingest_project_id

from local_rag.ingest.parse_files import parse_file  # noqa: F401 — test patch target

from local_rag.ingest.types import IngestResult

from local_rag.inference.hf_offline import configure_hf_offline

from local_rag.logger import log



configure_hf_offline()



_parse_file_chunks_with_quarantine = parse_file_chunks_with_quarantine

_process_file_chunks = process_file_chunks



_PROGRESS_TOTAL = 5





def _resolve_ingest_options(

    files: list[str] | None,

    *,

    clean_first: bool,

    formats: list[str] | None,

) -> tuple[list[str], bool, set[str] | None, list[str]]:

    import os



    errors: list[str] = []

    if files is not None:

        file_paths = [str(Path(p).resolve()) for p in files if str(p).strip()]

    else:

        files_env = os.getenv("INGEST_FILES", "").strip()

        if not files_env:

            errors.append("INGEST_FILES is required when no files argument is passed.")

            return [], clean_first, None, errors

        file_paths = [str(Path(p.strip()).resolve()) for p in files_env.split(",") if p.strip()]

        if os.getenv("INGEST_CLEAN_FIRST", "false").lower() == "true":

            clean_first = True

        formats_env = os.getenv("INGEST_FORMATS", "").strip()

        if formats_env and formats is None:

            formats = [e.strip() for e in formats_env.split(",") if e.strip()]

    allowed_exts = (

        {f".{e.strip().lstrip('.')}" for e in formats if e.strip()}

        if formats

        else None

    )

    return file_paths, clean_first, allowed_exts, errors





def _maybe_activate_context(ctx: object | None, *, config_already_active: bool) -> None:

    if ctx is None or config_already_active:

        return

    from local_rag.core.config_builder import activate_context_config

    activate_context_config(ctx)





def build_database(

    files: list[str] | None = None,

    *,

    clean_first: bool = False,

    formats: list[str] | None = None,

    ctx: object | None = None,

    on_progress: Callable[[str, int, int], None] | None = None,

    on_note: Callable[[str], None] | None = None,

    sweep_removed_sources_flag: bool = False,

    staging_roots: list[Path] | None = None,

    cancel_token: IngestCancelToken | None = None,

    dry_run: bool = False,

    config_already_active: bool = False,

    allow_unscoped: bool = False,

    ingest_source: str = "api:ingest",

) -> IngestResult:

    started = time.perf_counter()



    def _emit_progress(phase: str, completed: int, total: int) -> None:

        if on_progress is not None:

            on_progress(phase, completed, total)



    file_paths, clean_first, allowed_exts, setup_errors = _resolve_ingest_options(

        files,

        clean_first=clean_first,

        formats=formats,

    )

    from local_rag.ingest.org_context import prepare_ingest_org_context
    from local_rag.org.context import reset_active_org_id

    project_id = resolve_ingest_project_id(ctx)  # type: ignore[arg-type]
    org_token = prepare_ingest_org_context(ctx, allow_unscoped=allow_unscoped)
    try:
        _maybe_activate_context(ctx, config_already_active=config_already_active)

        from local_rag.runtime_config.access import active_rag_config
        from local_rag.models.routing import validate_embedding_route_for_ingest

        route_err = validate_embedding_route_for_ingest(active_rag_config().models.embedding_model)
        if route_err:
            setup_errors.append(route_err)



        from local_rag.security.manifest_policy import enforce_manifest_db_encryption



        manifest = getattr(ctx, "manifest", None) if ctx is not None else None

        enforce_manifest_db_encryption(manifest)



        early = ingest_result_for_setup_errors(

            setup_errors, started=started, dry_run=dry_run, files=files,

        )

        if early is not None:

            return early



        effective_sweep = sweep_removed_sources_flag or clean_first
        roots = staging_roots
        if roots is None and project_id:
            from local_rag.project.context import project_uploads_dir

            uploads = project_uploads_dir(project_id).resolve()
            if uploads.is_dir():
                roots = [uploads]

        log_ingest_banner(
            clean_first=clean_first,
            allowed_exts=allowed_exts,
            project_id=project_id,
        )

        all_files, skipped_paths = collect_source_files_with_skips(file_paths, allowed_exts)
        setup_errors.extend(skipped_paths)
        log.info("  Source           : staging uploads (%d file(s))", len(all_files))



        empty = ingest_result_if_no_files(

            all_files, setup_errors, started=started, dry_run=dry_run,

        )

        if empty is not None:

            return empty



        log.info("Found %d file(s) to consider.", len(all_files))

        if dry_run:

            log.info("Dry-run mode: no Chroma or BM25 writes will be committed.")



        _emit_progress("load_model", 0, _PROGRESS_TOTAL)

        from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction
        from local_rag.ingest.pipeline_log import log_step1_embedding_provider
        from local_rag.providers.factory import build_embedding_provider_for_model

        cfg = active_rag_config()
        _model_id = cfg.models.embedding_model
        embedding_fn = ProviderBackedEmbeddingFunction(
            _model_id, build_embedding_provider_for_model(_model_id), is_query=False
        )
        log_step1_embedding_provider(cfg, embedding_fn)



        return execute_ingest_pipeline(
            IngestPipelineOptions(
                all_files=all_files,
                clean_first=clean_first,
                dry_run=dry_run,
                effective_sweep=effective_sweep,
                project_id=project_id,
                roots=roots,
                cancel_token=cancel_token,
                setup_errors=setup_errors,
                started=started,
                ingest_source=ingest_source,
            ),
            embedding_fn=embedding_fn,
            cfg=cfg,
            emit_progress=_emit_progress,
            emit_note=on_note,
        )
    finally:
        reset_active_org_id(org_token)





if __name__ == "__main__":

    build_database(ingest_source="cli:build_db")


