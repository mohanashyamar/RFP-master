"""Dev stack URL discovery (LOCAL_RAG_DEV_MODE only)."""

from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException

from local_rag.runtime.public_urls import build_dev_stack_payload

router = APIRouter(prefix="/api/dev", tags=["dev"])


@router.get("/stack")
def get_dev_stack() -> dict:
    """Return public, internal, and worker backend URLs for local dev."""
    if os.getenv("LOCAL_RAG_DEV_MODE", "").strip().lower() not in {"1", "true", "yes"}:
        raise HTTPException(status_code=404, detail="Not available outside dev mode")
    return build_dev_stack_payload()
