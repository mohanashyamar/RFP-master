"""
tools/model-manager/server.py
------------------------------
Standalone FastAPI backend for the Model Manager UI.
Downloads HuggingFace models and uploads them to E2E EOS (S3-compatible) storage.

Run:
    cd tools/model-manager
    pip install fastapi uvicorn boto3 huggingface_hub requests
    python server.py
"""

import os
import re
import shutil
import asyncio
import threading
from pathlib import Path
from typing import Optional

import boto3
from botocore.exceptions import ClientError
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import requests

from http_responses import merge_responses, RESPONSE_400, RESPONSE_404, RESPONSE_502

# ── Configuration ──────────────────────────────────────────────────────────────
DOWNLOADS_DIR = Path(__file__).parent / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)

_HF_MODEL_ID = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_SAFE_FOLDER = re.compile(r"^[A-Za-z0-9._-]+$")
_CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("MODEL_MANAGER_CORS_ORIGINS", "http://127.0.0.1:7860").split(",")
    if origin.strip()
]
_BIND_HOST = os.getenv("MODEL_MANAGER_HOST", "127.0.0.1")
_BIND_PORT = int(os.getenv("MODEL_MANAGER_PORT", "7860"))

app = FastAPI(title="HF → E2E Model Manager")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


def _parse_hf_model_id(model_id: str) -> str:
    cleaned = model_id.strip()
    if not _HF_MODEL_ID.fullmatch(cleaned):
        raise ValueError("Invalid model_id; expected 'org/model-name'.")
    return cleaned


def _parse_local_folder(folder_name: str) -> str:
    cleaned = folder_name.strip()
    if not _SAFE_FOLDER.fullmatch(cleaned):
        raise ValueError("Invalid local folder name.")
    return cleaned


def _s3_upload_extra_args() -> dict[str, str]:
    """S3 uploads must verify bucket ownership (Sonar S7608 / AWS best practice)."""
    owner = (os.getenv("E2E_EXPECTED_BUCKET_OWNER") or "").strip()
    if not owner:
        raise RuntimeError(
            "E2E_EXPECTED_BUCKET_OWNER is required for S3 uploads. "
            "Set it to the AWS account ID that owns the target bucket."
        )
    return {"ExpectedBucketOwner": owner}

# ── State ──────────────────────────────────────────────────────────────────────
jobs: dict[str, dict] = {}  # job_id → {status, progress, message, logs}


# ── Schemas ────────────────────────────────────────────────────────────────────
class E2EConfig(BaseModel):
    access_key: str
    secret_key: str
    bucket_name: str
    endpoint_url: str = "https://objectstore.e2enetworks.net"

class DownloadRequest(BaseModel):
    model_id: str          # e.g. "nvidia/NV-Embed-v1"
    hf_token: Optional[str] = None
    e2e_config: Optional[E2EConfig] = None  # if set, auto-upload after download

class UploadRequest(BaseModel):
    local_model_id: str    # folder name inside downloads/
    e2e_config: E2EConfig
    prefix: str = ""       # optional S3 key prefix


# ── HuggingFace Helpers ────────────────────────────────────────────────────────
def _hf_search(query: str, token: Optional[str] = None, limit: int = 30) -> list:
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    
    params = {"limit": limit, "sort": "downloads", "direction": -1}
    if query:
        params["search"] = query

    resp = requests.get(
        "https://huggingface.co/api/models",
        params=params,
        headers=headers,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def _hf_model_info(model_id: str, token: Optional[str] = None) -> dict:
    safe_id = _parse_hf_model_id(model_id)
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = requests.get(
        f"https://huggingface.co/api/models/{safe_id}",
        headers=headers,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


# ── Background Workers ─────────────────────────────────────────────────────────
def _download_worker(job_id: str, model_id: str, hf_token: Optional[str],
                     e2e_config: Optional[E2EConfig]):
    """Download a model from HuggingFace into downloads/<model_id_safe>/"""
    from huggingface_hub import snapshot_download

    safe_id = _parse_hf_model_id(model_id)
    safe_name = safe_id.replace("/", "--")
    dest = DOWNLOADS_DIR / safe_name

    jobs[job_id] = {"phase": "download", "status": "running", "progress": 0,
                    "message": f"Downloading {model_id}...", "logs": []}

    def log(msg):
        jobs[job_id]["logs"].append(msg)
        jobs[job_id]["message"] = msg

    try:
        log(f"Starting download of '{safe_id}' from HuggingFace...")
        snapshot_download(
            repo_id=safe_id,
            local_dir=str(dest),
            token=hf_token or None,
        )
        jobs[job_id]["progress"] = 50
        log(f"Download complete → {dest}")

        if e2e_config:
            _upload_to_e2e(job_id, str(dest), safe_id, e2e_config, start_progress=50)
        else:
            jobs[job_id].update({"status": "done", "progress": 100,
                                   "message": "Download complete!"})

    except Exception as exc:
        jobs[job_id].update({"status": "error", "message": str(exc)})
        log(f"ERROR: {exc}")


def _upload_worker(job_id: str, local_model_id: str, e2e_config: E2EConfig, prefix: str):
    safe_id = _parse_hf_model_id(local_model_id)
    safe_name = safe_id.replace("/", "--")
    local_path = DOWNLOADS_DIR / safe_name
    if not local_path.exists():
        jobs[job_id] = {"status": "error", "message": f"Folder not found: {local_path}",
                         "progress": 0, "logs": []}
        return

    jobs[job_id] = {"phase": "upload", "status": "running", "progress": 0,
                    "message": "Starting upload...", "logs": []}
    _upload_to_e2e(job_id, str(local_path), safe_id, e2e_config,
                   prefix=prefix, start_progress=0)


def _upload_to_e2e(job_id: str, local_dir: str, model_id: str,
                   cfg: E2EConfig, prefix: str = "", start_progress: int = 0):
    def log(msg):
        jobs[job_id]["logs"].append(msg)
        jobs[job_id]["message"] = msg

    try:
        s3 = boto3.client(
            "s3",
            aws_access_key_id=cfg.access_key,
            aws_secret_access_key=cfg.secret_key,
            endpoint_url=cfg.endpoint_url,
        )

        all_files = [p for p in Path(local_dir).rglob("*") if p.is_file()]
        total = len(all_files)
        log(f"Uploading {total} file(s) to bucket '{cfg.bucket_name}'...")

        for i, fp in enumerate(all_files):
            rel = os.path.relpath(str(fp), local_dir)
            key = f"{prefix}/{rel}".lstrip("/") if prefix else rel
            log(f"  [{i+1}/{total}] {key}")
            s3.upload_file(
                str(fp),
                cfg.bucket_name,
                key,
                ExtraArgs=_s3_upload_extra_args(),
            )
            jobs[job_id]["progress"] = start_progress + int((i + 1) / total * (100 - start_progress))

        jobs[job_id].update({"status": "done", "progress": 100,
                               "message": f"Successfully uploaded {total} file(s) to E2E!"})
        log("Upload complete!")

    except Exception as exc:
        jobs[job_id].update({"status": "error", "message": str(exc)})
        log(f"ERROR: {exc}")


# ── API Routes ─────────────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def root():
    html = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html)


@app.get("/api/search", responses=merge_responses(RESPONSE_502))
async def search_models(q: str = "", token: Optional[str] = None):
    try:
        results = _hf_search(q, token)
        return {"models": [
            {
                "id": m.get("id", ""),
                "downloads": m.get("downloads", 0),
                "likes": m.get("likes", 0),
                "tags": m.get("tags", [])[:6],
                "lastModified": m.get("lastModified", ""),
                "gated": m.get("gated", False) != False,
                "private": m.get("private", False),
            }
            for m in results
        ]}
    except Exception as e:
        raise HTTPException(502, str(e))


@app.get("/api/model-info", responses=merge_responses(RESPONSE_502))
async def model_info(model_id: str, token: Optional[str] = None):
    try:
        info = _hf_model_info(model_id, token)
        siblings = info.get("siblings", [])
        total_bytes = sum(s.get("size", 0) for s in siblings if s.get("size"))
        return {
            "id": info.get("id"),
            "tags": info.get("tags", []),
            "files": len(siblings),
            "total_size_gb": round(total_bytes / 1e9, 2) if total_bytes else None,
            "siblings": [{"name": s["rfilename"], "size": s.get("size")} for s in siblings[:30]],
        }
    except Exception as e:
        raise HTTPException(502, str(e))


@app.post("/api/download", responses=merge_responses(RESPONSE_400))
async def start_download(req: DownloadRequest):
    import uuid
    try:
        _parse_hf_model_id(req.model_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job_id = str(uuid.uuid4())[:8]
    t = threading.Thread(
        target=_download_worker,
        args=(job_id, req.model_id, req.hf_token, req.e2e_config),
        daemon=True,
    )
    t.start()
    return {"job_id": job_id}


@app.post("/api/upload", responses=merge_responses(RESPONSE_400))
async def start_upload(req: UploadRequest):
    import uuid
    try:
        _parse_hf_model_id(req.local_model_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    job_id = str(uuid.uuid4())[:8]
    t = threading.Thread(
        target=_upload_worker,
        args=(job_id, req.local_model_id, req.e2e_config, req.prefix),
        daemon=True,
    )
    t.start()
    return {"job_id": job_id}


@app.get("/api/job/{job_id}", responses=merge_responses(RESPONSE_404))
async def get_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(404, "Job not found")
    return jobs[job_id]


@app.get("/api/local-models")
async def list_local_models():
    if not DOWNLOADS_DIR.exists():
        return {"models": []}
    models = []
    for d in DOWNLOADS_DIR.iterdir():
        if d.is_dir():
            files = list(d.rglob("*"))
            total = sum(f.stat().st_size for f in files if f.is_file())
            models.append({
                "folder": d.name,
                "model_id": d.name.replace("--", "/"),
                "files": len([f for f in files if f.is_file()]),
                "size_gb": round(total / 1e9, 2),
            })
    return {"models": models}


@app.delete(
    "/api/local-models/{folder_name}",
    responses=merge_responses(RESPONSE_400, RESPONSE_404),
)
async def delete_local_model(folder_name: str):
    try:
        safe_folder = _parse_local_folder(folder_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    path = DOWNLOADS_DIR / safe_folder
    if not path.exists():
        raise HTTPException(404, "Not found")
    shutil.rmtree(str(path))
    return {"message": f"Deleted {folder_name}"}


@app.get("/api/bucket-models", responses=merge_responses(RESPONSE_502))
async def list_bucket_models(access_key: str, secret_key: str,
                              bucket_name: str,
                              endpoint_url: str = "https://objectstore.e2enetworks.net"):
    try:
        s3 = boto3.client("s3", aws_access_key_id=access_key,
                          aws_secret_access_key=secret_key, endpoint_url=endpoint_url)
        owner = (os.getenv("E2E_EXPECTED_BUCKET_OWNER") or "").strip()
        list_kwargs: dict = {"Bucket": bucket_name}
        if owner:
            list_kwargs["ExpectedBucketOwner"] = owner
        resp = s3.list_objects_v2(**list_kwargs)
        objects = resp.get("Contents", [])
        return {"objects": [{"key": o["Key"], "size_mb": round(o["Size"]/1e6, 1),
                              "last_modified": str(o["LastModified"])} for o in objects[:100]]}
    except Exception as e:
        raise HTTPException(502, str(e))


if __name__ == "__main__":
    import uvicorn
    print("=" * 60)
    print("  HuggingFace -> E2E Model Manager")
    print("  Open: http://localhost:7860")
    print("=" * 60)
    uvicorn.run(app, host=_BIND_HOST, port=_BIND_PORT)
