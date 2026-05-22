"""
api/routes/bench.py
-------------------
Internal playground API — isolated ``vector_db/_bench`` index.

Does not read ``projects/.active_project`` or update product fingerprints.
"""

from __future__ import annotations
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


import shutil
import threading
from pathlib import Path
from typing import Any, List, Optional

import chromadb
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from api.ingest_runtime import (
    list_ingest_files,
    merge_bench_ingest_env,
    new_job_state,
    run_ingest_job,
)
from api.models import ChunkResult, SearchRequest, SearchResponse
from local_rag.bench.context import (
    bench_runtime_context,
    bench_vectorstore_context,
    reset_bench_load_cache,
)
from local_rag.bench.paths import bench_uploads_path, bench_vector_db_path
from local_rag.logger import log, log_context

_MAX_BENCH_UPLOAD_BYTES = 100 * 1024 * 1024

router = APIRouter(prefix="/api/bench", tags=["bench-playground"])

_lock = threading.Lock()
_job = new_job_state()


def _on_bench_ingest_success() -> None:
    with bench_runtime_context():
        from local_rag import vectorstore
        from local_rag.bench.catalog import refresh_bench_after_ingest

        refresh_bench_after_ingest()
        from local_rag.index import operations as index_ops
        index_ops.reload_store()
    with _lock:
        _job["logs"].append("Playground index updated — BM25 and chunk caches refreshed.")


@router.get("/health")
async def bench_health() -> dict[str, Any]:
    from local_rag.bench.catalog import bench_playground_status

    with bench_runtime_context():
        from local_rag import config

        st = bench_playground_status()
        embedding_model = config.EMBEDDING_MODEL
    chunk_ready = st["chunk_count"] > 0
    return {
        "status": "ok" if chunk_ready else "degraded",
        "db_ready": chunk_ready,
        "chunk_count": st["chunk_count"],
        "embedding_model": embedding_model,
        "db_path": st["db_path"],
        "surface": "bench_playground",
    }


@router.get("/status")
async def bench_status() -> dict[str, Any]:
    from local_rag.bench.catalog import bench_playground_status

    with bench_runtime_context():
        from local_rag import config

        st = bench_playground_status()
        st["embedding_model"] = config.EMBEDDING_MODEL
    return st


@router.post("/ingest/upload", responses=merge_responses(RESPONSE_400, RESPONSE_500))
async def bench_upload(files: List[UploadFile] = File(...)) -> dict[str, Any]:
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    with log_context(phase="bench-upload"):
        uploads = bench_uploads_path()
        saved: list[dict[str, str]] = []
        rejected: list[str] = []
        for upload in files:
            raw_name = upload.filename
            if not raw_name or not str(raw_name).strip():
                rejected.append("(missing filename)")
                continue
            safe_name = Path(raw_name).name
            if not safe_name or safe_name in {".", ".."}:
                rejected.append(raw_name)
                continue
            ext = Path(safe_name).suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                rejected.append(raw_name)
                continue
            dest = uploads / safe_name
            if dest.exists():
                stem, suffix = dest.stem, dest.suffix
                i = 1
                while dest.exists():
                    dest = uploads / f"{stem}_{i}{suffix}"
                    i += 1
            try:
                content = await upload.read()
            except Exception as exc:
                log.exception("BENCH upload read failed for %s", safe_name)
                raise HTTPException(
                    status_code=400,
                    detail=f"Failed to read upload {safe_name}: {exc}",
                ) from exc
            if len(content) > _MAX_BENCH_UPLOAD_BYTES:
                rejected.append(
                    f"{raw_name} (exceeds {_MAX_BENCH_UPLOAD_BYTES // (1024 * 1024)} MB playground limit)"
                )
                continue
            try:
                dest.write_bytes(content)
            except OSError as exc:
                log.exception("BENCH upload write failed for %s", safe_name)
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to save {safe_name}: {exc}",
                ) from exc
            log.info("BENCH upload staged: %s (%d bytes)", dest.name, len(content))
            saved.append({"original_filename": raw_name, "saved_as": dest.name})
        if not saved and not rejected:
            raise HTTPException(status_code=400, detail="No files provided.")
        if not saved and rejected:
            raise HTTPException(
                status_code=400,
                detail=f"No files accepted. Rejected: {', '.join(rejected)}",
            )
        return {
            "flow": "bench_playground",
            "uploaded": saved,
            "rejected": rejected,
            "staged_count": len(saved),
        }


@router.get("/ingest/files")
def bench_list_files() -> dict[str, Any]:
    from local_rag.bench.catalog import list_bench_upload_catalog

    with log_context(phase="bench-ingest"):
        return list_bench_upload_catalog()


# Legacy paths (early bench UI used /api/bench/* without /ingest prefix).
@router.post("/upload", include_in_schema=False)
async def bench_upload_legacy(files: List[UploadFile] = File(...)) -> dict[str, Any]:
    return await bench_upload(files)


@router.get("/files", include_in_schema=False)
def bench_list_files_legacy() -> dict[str, Any]:
    return bench_list_files()


class BenchStartRequest(BaseModel):
    formats: Optional[list[str]] = None
    clean_first: bool = False


@router.post("/ingest/start", responses=merge_responses(RESPONSE_400, RESPONSE_409))
def bench_start_ingest(req: BenchStartRequest) -> dict[str, Any]:
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    with _lock:
        if _job["running"]:
            raise HTTPException(status_code=409, detail="Playground ingestion already running.")
        _job["running"] = True
        _job["status"] = "starting"
    uploads = bench_uploads_path()
    staged = [
        str(f) for f in sorted(uploads.rglob("*"))
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    if not staged and not req.clean_first:
        with _lock:
            _job["running"] = False
            _job["status"] = "idle"
        raise HTTPException(
            status_code=400,
            detail="No files staged in the playground. Upload sample files first.",
        )

    def _run() -> None:
        run_ingest_job(
            job=_job,
            lock=_lock,
            staged_paths=staged,
            clean_first=req.clean_first,
            formats=req.formats,
            merge_env=merge_bench_ingest_env,
            on_success=_on_bench_ingest_success,
            project_id=None,
            phase="bench-ingest",
        )

    threading.Thread(target=_run, daemon=True).start()
    return {
        "status": "started",
        "flow": "bench_playground",
        "file_count": len(staged),
    }


@router.get("/ingest/job")
def bench_job_status() -> dict[str, Any]:
    with _lock:
        return dict(_job)


@router.get("/job", include_in_schema=False)
def bench_job_status_legacy() -> dict[str, Any]:
    return bench_job_status()


@router.post("/ingest/reload")
def bench_reload() -> dict[str, Any]:
    reset_bench_load_cache()
    with bench_vectorstore_context(phase="bench-ingest"):
        from local_rag import vectorstore

        from local_rag.index import operations as index_ops

        ok = index_ops.reload_store(force=True)
        count = index_ops.get_chunk_count()
    return {"status": "ok" if ok else "error", "chunks": count}


@router.post("/start", include_in_schema=False)
def bench_start_ingest_legacy(req: BenchStartRequest) -> dict[str, Any]:
    return bench_start_ingest(req)


@router.post("/reload", include_in_schema=False)
def bench_reload_legacy() -> dict[str, Any]:
    return bench_reload()


@router.delete("/ingest/files/{filename}", responses=merge_responses(RESPONSE_409, RESPONSE_500))
def bench_delete_file(filename: str) -> dict[str, str]:
    with _lock:
        if _job["running"]:
            raise HTTPException(status_code=409, detail="Wait for playground ingest to finish.")
    staged_file = bench_uploads_path() / filename
    if staged_file.exists():
        staged_file.unlink()
        return {"status": "deleted", "from": "staging"}
    from local_rag.bench.catalog import delete_bench_indexed_source

    with bench_runtime_context():
        with log_context(phase="bench-ingest"):
            try:
                delete_bench_indexed_source(filename)
            except Exception as exc:
                log.exception("BENCH delete indexed failed for %s", filename)
                raise HTTPException(
                    status_code=500,
                    detail=f"Playground delete failed: {exc}",
                ) from exc
    return {"status": "deleted", "from": "index"}


@router.delete("/files/{filename}", include_in_schema=False)
def bench_delete_file_legacy(filename: str) -> dict[str, str]:
    return bench_delete_file(filename)


@router.post("/ingest/clean", responses=RESPONSE_409)
def bench_clean() -> dict[str, str]:
    with _lock:
        if _job["running"]:
            raise HTTPException(status_code=409, detail="Wait for playground ingest to finish.")
    reset_bench_load_cache()
    with bench_runtime_context():
        from local_rag import config, vectorstore
        from local_rag.bench.catalog import wipe_bench_bm25_files
        from local_rag.vectorstore import bump_kb_revision_marker

        client = chromadb.PersistentClient(path=str(config.active_vector_db_path()))
        try:
            client.delete_collection(config.active_collection_name())
        except Exception:
            pass
        wipe_bench_bm25_files()
        uploads = bench_uploads_path()
        if uploads.exists():
            shutil.rmtree(uploads, ignore_errors=True)
        uploads.mkdir(parents=True, exist_ok=True)
        bump_kb_revision_marker()
        from local_rag.index import operations as index_ops

        index_ops.reset_store_binding()
    with _lock:
        _job.update(status="idle", logs=[], started_at=None, finished_at=None)
    with log_context(phase="bench-ingest"):
        log.info("BENCH clean done — playground index wiped")
    return {"status": "cleaned"}


@router.post("/clean", include_in_schema=False)
def bench_clean_legacy() -> dict[str, str]:
    return bench_clean()


@router.post("/search", response_model=SearchResponse, responses=RESPONSE_503)
async def bench_search(req: SearchRequest) -> SearchResponse:
    from local_rag.index.chroma_filters import build_chroma_where
    from local_rag.retrieval import execute_retrieval

    with bench_vectorstore_context(phase="bench-search"):
        from local_rag import vectorstore

        if not vectorstore.is_ready():
            msg = vectorstore.status().message or "Playground index not loaded."
            raise HTTPException(
                status_code=503,
                detail=f"Playground is not ready. Upload files and run Ingest on the Playground corpus tab. ({msg})",
            )
        if vectorstore.status().chunk_count == 0:
            return SearchResponse(
                query=req.query,
                status="empty_kb",
                message="Playground index is ready but empty.",
                results=[],
                total_found=0,
            )
        where = build_chroma_where(
            filter_source=req.filter_source,
            filter_doc_type=req.filter_doc_type,
            filter_team=req.filter_team,
            filter_doc_year=req.filter_doc_year,
            filter_corpus_type=req.filter_corpus_type,
            filter_business_unit=req.filter_business_unit,
        )
        outcome = execute_retrieval(
            query=req.query,
            max_results=req.max_results,
            where=where,
            query_variants=req.query_variants or None,
        )
    display = outcome.results if outcome.status == "ok" else []
    debug = outcome.results if outcome.status != "ok" else []
    chunks = [
        ChunkResult(
            document=r.document,
            source=r.source,
            doc_type=r.doc_type,
            page=r.page,
            vector_score=r.vector_score,
            rerank_score=r.rerank_score,
            chunk_id=r.chunk_id,
        )
        for r in display
    ]
    debug_chunks = [
        ChunkResult(
            document=r.document,
            source=r.source,
            doc_type=r.doc_type,
            page=r.page,
            vector_score=r.vector_score,
            rerank_score=r.rerank_score,
            chunk_id=r.chunk_id,
        )
        for r in debug
    ]
    return SearchResponse(
        query=req.query,
        status=outcome.status,
        message=outcome.message,
        results=chunks,
        total_found=len(chunks),
        metadata={
            "variant_count": outcome.metadata.variant_count,
            "variant_failures": outcome.metadata.variant_failures,
            "candidate_count": outcome.metadata.candidate_count,
            "rerank_count": outcome.metadata.rerank_count,
            "source_count": outcome.metadata.source_count,
            "retrieval_ms": outcome.metadata.retrieval_ms,
            "rerank_ms": outcome.metadata.rerank_ms,
            "total_ms": outcome.metadata.total_ms,
            "top_score": outcome.metadata.top_score,
            "used_rescue": outcome.metadata.used_rescue,
        },
        debug_results=[c.model_dump() for c in debug_chunks],
    )


class ProbeRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    load_weights: bool = False


class ValidateComboRequest(BaseModel):
    embedding_model: str = Field(..., min_length=1)
    reranker_model: str = Field(..., min_length=1)


class BenchGenerateRequest(BaseModel):
    question: str
    max_results: int = Field(default=5, ge=1, le=20)
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None


@router.post("/generate", responses=merge_responses(RESPONSE_400, RESPONSE_502, RESPONSE_503))
async def bench_generate(req: BenchGenerateRequest) -> dict[str, Any]:
    import time
    from local_rag.generation.pipeline import GenerationPipeline
    from local_rag.index.chroma_filters import build_chroma_where

    with bench_vectorstore_context(phase="bench-generate"):
        from local_rag import vectorstore

        if not vectorstore.is_ready():
            msg = vectorstore.status().message or "Playground not loaded."
            raise HTTPException(status_code=503, detail=f"Playground not ready. ({msg})")
        pipeline = GenerationPipeline({})
        where = build_chroma_where(
            filter_source=req.filter_source,
            filter_doc_type=req.filter_doc_type,
            filter_team=req.filter_team,
            filter_doc_year=req.filter_doc_year,
            filter_corpus_type=req.filter_corpus_type,
            filter_business_unit=req.filter_business_unit,
        )
        try:
            result = await pipeline.retrieve_and_generate(
                question=req.question,
                max_results=req.max_results,
                where=where,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc
    outcome = result.outcome
    if outcome.status in {"empty_kb", "no_match", "retrieval_error"}:
        return {
            "question": req.question,
            "answer": "Information not found in playground index.",
            "sources": [],
            "results": [],
            "status": outcome.status,
            "message": outcome.message,
        }
    sources = list({r.source for r in outcome.results})
    return {
        "question": req.question,
        "answer": result.answer,
        "sources": sources,
        "results": [
            {
                "document": r.document,
                "source": r.source,
                "doc_type": r.doc_type,
                "page": r.page,
                "vector_score": r.vector_score,
                "rerank_score": r.rerank_score,
                "chunk_id": r.chunk_id,
            }
            for r in outcome.results
        ],
        "status": outcome.status,
        "generation_ms": result.generation_ms,
    }


@router.post("/models/probe")
async def bench_probe_model_route(req: ProbeRequest) -> dict[str, Any]:
    from local_rag.compatibility import probe_model

    with bench_runtime_context():
        result = probe_model(req.model_id, load_weights=req.load_weights)
    return result.to_dict()


@router.post("/models/validate-combo")
async def bench_validate_combo(req: ValidateComboRequest) -> dict[str, Any]:
    from local_rag import config
    from local_rag.compatibility import probe_model
    from local_rag.compatibility.fingerprint import IndexFingerprint, compare_fingerprints
    from local_rag.compatibility.pairing import validate_rerank_pairing

    embed_probe = probe_model(req.embedding_model, load_weights=False)
    issues = validate_rerank_pairing(req.embedding_model, req.reranker_model)
    stored_dims: int | None = None
    chunk_count = 0
    with bench_vectorstore_context(phase="bench-models"):
        try:
            client = chromadb.PersistentClient(path=str(bench_vector_db_path()))
            coll = client.get_collection(name=config.active_collection_name())
            chunk_count = int(coll.count())
            if chunk_count > 0:
                row = coll.get(limit=1, include=["embeddings"])
                embs = row.get("embeddings") or []
                if embs and len(embs[0]) > 0:
                    stored_dims = len(embs[0])
        except Exception:
            stored_dims = None
            chunk_count = 0
    current = IndexFingerprint(
        embedding_model=req.embedding_model,
        embedding_provider="local",
        dimensions=int(embed_probe.dimensions or 0),
        embedding_family=str(embed_probe.embedding_family or "bge"),
        chunk_tokens=int(config.INGEST_CHUNK_SIZE_TOKENS),
        overlap_tokens=int(config.INGEST_CHUNK_OVERLAP_TOKENS),
    )
    stored = None
    if stored_dims:
        stored = IndexFingerprint(
            embedding_model=req.embedding_model,
            embedding_provider="local",
            dimensions=stored_dims,
            embedding_family=current.embedding_family,
            chunk_tokens=current.chunk_tokens,
            overlap_tokens=current.overlap_tokens,
        )
    fp_issues = compare_fingerprints(stored, current) if stored else []
    product_blocked = any(i.severity == "block" for i in fp_issues)
    labels = []
    if chunk_count == 0:
        labels.append("compatible_new_index")
    elif product_blocked:
        labels.append("blocked_in_product")
        labels.append("requires_reingest")
    elif fp_issues:
        labels.append("requires_reingest")
    else:
        labels.append("compatible_with_playground")
    return {
        "embedding_model": req.embedding_model,
        "reranker_model": req.reranker_model,
        "embedding_dimensions": embed_probe.dimensions,
        "stored_dimensions": stored_dims,
        "playground_chunk_count": chunk_count,
        "pairing_issues": [i.__dict__ for i in issues],
        "fingerprint_issues": [i.__dict__ for i in fp_issues],
        "labels": labels,
        "product_would_block": product_blocked,
    }
