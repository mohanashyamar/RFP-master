"""
api/routes/ingest.py
--------------------
Strict temporary-upload ingestion flow used by the UI Knowledge Base page.

Lifecycle:
  upload -> staging (vector_db/uploads) -> manual ingest start -> index -> delete staged files on success
  If ingest fails, staged files are preserved for retry.

Endpoints
---------
  POST /api/ingest/upload            Stage uploaded files (temporary only)
  GET  /api/ingest/files             List indexed + pending staged files
  POST /api/ingest/start             Ingest staged files into vector DB
  GET  /api/ingest/job               Poll running job status/logs
  DELETE /api/ingest/files/{filename}Delete file from staging or index
  POST /api/ingest/clean             Wipe vector DB + BM25 + staging
  POST /api/ingest/reload            Hot-reload vectorstore from disk
"""

from __future__ import annotations

import hashlib
import shutil
import threading
import time
from pathlib import Path
from typing import Optional, List

from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel
from local_rag.logger import log, log_context

router = APIRouter(prefix="/api/ingest", tags=["ingest"])

ROOT = Path(__file__).parent.parent.parent


def _uploads_dir() -> Path:
    from local_rag.project.context import resolve_uploads_dir
    return resolve_uploads_dir()

_lock = threading.Lock()
_job: dict = {
    "running":     False,
    "status":      "idle",   # idle | running | done | error
    "logs":        [],
    "started_at":  None,
    "finished_at": None,
}


def _active_project_id() -> str | None:
    from local_rag.project.context import get_active_project_id
    return get_active_project_id()


def _merge_ingest_env(env: dict) -> None:
    """Ensure ingest subprocess sees manifest-mapped INGEST_* keys."""
    import os
    from local_rag.project.loader import load_manifest, manifest_to_env_updates

    ingest_keys = (
        "INGEST_CORPUS_TAGS",
        "INGEST_ENRICH_METADATA",
        "INGEST_PDF_TABLE_MODE",
        "INGEST_EXCEL_MARKDOWN_MODE",
        "INGEST_CHUNK_SIZE_TOKENS",
        "INGEST_CHUNK_OVERLAP_TOKENS",
        "INGEST_MIN_CHUNK_CHARS",
        "INGEST_PARENT_CHILD_ROLLUP",
    )
    project_id = _active_project_id()
    if project_id:
        manifest = load_manifest(project_id)
        if manifest is not None:
            for key, value in manifest_to_env_updates(manifest).items():
                if key.startswith("INGEST_") or key in ingest_keys:
                    env[key] = value
    for key in ingest_keys:
        if key in os.environ:
            env[key] = os.environ[key]


def _run_job(clean_first: bool, formats: list[str] | None, staged_paths: list[str]) -> None:
    project_id = _active_project_id()
    with log_context(project_id=project_id, phase="ingest"):
        with _lock:
            _job.update(running=True, status="running",
                        logs=[], started_at=time.time(), finished_at=None)

        log.info(
            f"INGEST job started | clean_first={clean_first} | "
            f"files={len(staged_paths)} | formats={','.join(formats) if formats else 'all'}"
        )
        exit_code = 1
        try:
            import os
            import subprocess
            import sys

            def _capture(msg: str) -> None:
                stripped = msg.rstrip()
                if stripped:
                    with _lock:
                        _job["logs"].append(stripped)
                    log.info(stripped)

            env = os.environ.copy()
            _merge_ingest_env(env)
            env["INGEST_FILES"] = ",".join(staged_paths)
            env["INGEST_CLEAN_FIRST"] = "true" if clean_first else "false"
            if formats:
                env["INGEST_FORMATS"] = ",".join(formats)
            else:
                env.pop("INGEST_FORMATS", None)
            script = ROOT / "src" / "local_rag" / "ingest" / "build_db.py"
            src_path = str(ROOT / "src")
            env["PYTHONPATH"] = src_path + os.pathsep + env.get("PYTHONPATH", "")
            proc = subprocess.run(
                [sys.executable, str(script)],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            exit_code = proc.returncode
            for line in (proc.stdout or "").splitlines():
                _capture(line)
            for line in (proc.stderr or "").splitlines():
                if line.strip():
                    _capture(line)

        except Exception as exc:
            with _lock:
                _job["logs"].append(f"ERROR: {exc}")
            log.error(f"INGEST job exception: {exc}")

        final_status = "done" if exit_code == 0 else "error"

        if final_status == "done" and staged_paths:
            for p in staged_paths:
                try:
                    Path(p).unlink(missing_ok=True)
                except Exception:
                    pass

        if final_status == "done":
            try:
                from local_rag import vectorstore
                vectorstore.db.load()
                with _lock:
                    _job["logs"].append("Vectorstore reloaded — new chunks are searchable.")
                log.info("Vectorstore reloaded after ingest")
            except Exception as exc:
                with _lock:
                    _job["logs"].append(f"Reload warning: {exc}")
                log.warning(f"Vectorstore reload warning: {exc}")
            try:
                from local_rag.project.loader import finalize_ingest_for_active_project
                finalize_ingest_for_active_project()
                with _lock:
                    _job["logs"].append("Project index status updated.")
                log.info("Project index fingerprint updated")
            except Exception as exc:
                with _lock:
                    _job["logs"].append(f"Fingerprint update warning: {exc}")
                log.warning(f"Fingerprint update warning: {exc}")

        if final_status == "done":
            log.info("INGEST job done")
        else:
            log.error(f"INGEST job failed | exit_code={exit_code}")

        with _lock:
            _job.update(running=False, status=final_status, finished_at=time.time())


# ── Routes ─────────────────────────────────────────────────────────────────────

@router.post("/upload")
async def upload_files(files: List[UploadFile] = File(...)):
    """
    Save uploaded files to the staging area (vector_db/uploads/).
    Files stay there until the user clicks Ingest, then they are processed
    and deleted — ChromaDB is the only permanent store.
    """
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    uploads = _uploads_dir()
    uploads.mkdir(parents=True, exist_ok=True)

    saved    = []
    rejected = []

    for upload in files:
        ext = Path(upload.filename).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            rejected.append(upload.filename)
            continue

        safe_name = Path(upload.filename).name
        dest = uploads / safe_name

        # Avoid overwriting: append _1, _2, … if the name is already taken
        if dest.exists():
            stem, suffix = dest.stem, dest.suffix
            i = 1
            while dest.exists():
                dest = uploads / f"{stem}_{i}{suffix}"
                i += 1

        content = await upload.read()
        dest.write_bytes(content)
        log.info(f"UPLOAD staged: {dest.name} ({len(content):,} bytes)")
        saved.append({"original_filename": upload.filename, "saved_as": dest.name})

    return {
        "flow": "temporary_upload",
        "uploaded": saved,
        "rejected": rejected,
        "staged_count": len(saved),
    }


@router.get("/files")
def list_files():
    """
    Return two groups:
      - 'indexed'  — unique source names already in ChromaDB
      - 'pending'  — files sitting in the upload staging area, not yet ingested
    """
    from local_rag import vectorstore
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    uploads = _uploads_dir()
    uploads.mkdir(parents=True, exist_ok=True)

    # ── Indexed: pull unique sources from ChromaDB metadata ────────────────────
    indexed_sources: dict[str, dict] = {}   # name -> {doc_hash, chunk_count}
    indexed_hashes:  set[str]        = set()

    if vectorstore.is_ready():
        try:
            data = vectorstore.db._collection.get(include=["metadatas"])
            for m in data["metadatas"]:
                src  = m.get("source", "")
                hsh  = m.get("doc_hash", "")
                if not src:
                    continue
                if src not in indexed_sources:
                    indexed_sources[src] = {"doc_hash": hsh, "chunk_count": 0}
                indexed_sources[src]["chunk_count"] += 1
                indexed_hashes.add(hsh)
        except Exception:
            pass

    files = []

    for name, info in sorted(indexed_sources.items()):
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        files.append({
            "name":        name,
            "ext":         ext,
            "size_kb":     None,
            "doc_hash":    info["doc_hash"],
            "chunk_count": info["chunk_count"],
            "status":      "indexed",
        })

    # ── Pending: files in staging dir not yet in the index ────────────────────
    for f in sorted(_uploads_dir().rglob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        doc_hash = hashlib.md5(f.read_bytes()).hexdigest()[:12]
        # Skip if a file with the same hash is already indexed
        if doc_hash in indexed_hashes:
            f.unlink(missing_ok=True)   # clean up duplicate
            continue
        files.append({
            "name":        f.name,
            "ext":         f.suffix.lower().lstrip("."),
            "size_kb":     round(f.stat().st_size / 1024, 1),
            "doc_hash":    doc_hash,
            "chunk_count": None,
            "status":      "pending",
        })

    return {"files": files}


class StartRequest(BaseModel):
    formats:     Optional[list[str]] = None
    clean_first: bool = False


@router.post("/start")
def start_ingest(req: StartRequest):
    """
    Ingest all files currently in the staging area.
    Returns 400 if there is nothing staged (and clean_first is False).
    Returns 409 if a job is already running.
    """
    with _lock:
        if _job["running"]:
            raise HTTPException(status_code=409, detail="Ingestion already running.")

    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    uploads = _uploads_dir()
    uploads.mkdir(parents=True, exist_ok=True)
    staged = [
        str(f) for f in sorted(_uploads_dir().rglob("*"))
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not staged and not req.clean_first:
        raise HTTPException(
            status_code=400,
            detail="No files are staged for ingestion. Upload files first.",
        )

    log.info(
        f"INGEST start requested | clean_first={req.clean_first} | "
        f"staged={len(staged)} files | formats={','.join(req.formats) if req.formats else 'all'}"
    )

    thread = threading.Thread(
        target=_run_job,
        args=(req.clean_first, req.formats, staged),
        daemon=True,
    )
    thread.start()
    return {
        "status": "started",
        "flow": "temporary_upload",
        "file_count": len(staged),
        "cleanup_on_success": True,
        "keep_on_failure": True,
    }


@router.get("/job")
def job_status():
    """Return current job state and all accumulated log lines."""
    with _lock:
        return dict(_job)


@router.delete("/files/{filename}")
def delete_file(filename: str):
    """
    Remove a file from the index (delete all its chunks from ChromaDB + BM25)
    or from the staging area if it hasn't been ingested yet.
    """
    with _lock:
        if _job["running"]:
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running — wait for it to finish first.",
            )

    # ── Delete from staging if present ────────────────────────────────────────
    staged_file = _uploads_dir() / filename
    if staged_file.exists():
        staged_file.unlink()
        log.info(f"INGEST delete staged: {filename}")
        return {"status": "deleted", "from": "staging"}

    # ── Delete from ChromaDB ───────────────────────────────────────────────────
    from local_rag import vectorstore
    from local_rag.vectorstore import bump_kb_revision_marker

    if not vectorstore.is_ready():
        raise HTTPException(status_code=503, detail="Vector store not ready.")

    try:
        vectorstore.db._collection.delete(where={"source": {"$eq": filename}})
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"ChromaDB delete failed: {exc}")

    try:
        from local_rag.index.bm25_store import rebuild_bm25_from_collection
        rebuild_bm25_from_collection(vectorstore.db._collection)
    except Exception as exc:
        log.warning(f"BM25 rebuild after delete failed: {exc}")

    bump_kb_revision_marker()
    vectorstore.db.load()

    log.info(f"INGEST delete indexed: {filename}")
    return {"status": "deleted", "from": "index"}


@router.post("/clean")
def clean_database():
    """
    Wipe the vector DB collection, BM25 index, and staging area.
    Resets the in-memory vectorstore.
    """
    with _lock:
        if _job["running"]:
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running — wait for it to finish first.",
            )

    import chromadb
    from local_rag import config, vectorstore
    from local_rag.vectorstore import bump_kb_revision_marker

    client = chromadb.PersistentClient(path=str(config.active_vector_db_path()))
    try:
        client.delete_collection(config.active_collection_name())
    except Exception:
        pass

    bm25_path = config.active_vector_db_path() / "bm25_index.pkl"
    if bm25_path.exists():
        bm25_path.unlink()

    # Wipe staging area too
    uploads = _uploads_dir()
    if uploads.exists():
        shutil.rmtree(uploads, ignore_errors=True)

    bump_kb_revision_marker()
    vectorstore.db._collection   = None
    vectorstore.db._bm25_payload = None
    vectorstore.db._source_files = []
    vectorstore.db.load()

    with _lock:
        _job.update(status="idle", logs=[], started_at=None, finished_at=None)

    log.info("INGEST clean done — vector DB, BM25 index, and staging area wiped")
    return {"status": "cleaned"}


@router.post("/reload")
def reload_vectorstore():
    """Hot-reload the vectorstore from disk without restarting the API."""
    from local_rag import vectorstore
    ok = vectorstore.db.load()
    return {"status": "ok" if ok else "error",
            "chunks": vectorstore.db._collection.count() if vectorstore.is_ready() else 0}
