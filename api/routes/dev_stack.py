"""Dev stack URL discovery (local dev deploy profile only)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.openapi_responses import RESPONSE_404
from local_rag.runtime.dev_mode import is_dev_mode
from local_rag.runtime.public_urls import build_dev_stack_payload

router = APIRouter(prefix="/api/dev", tags=["dev"])


@router.get("/stack", responses=RESPONSE_404)
def get_dev_stack() -> dict:
    """Return public, internal, and worker backend URLs for local dev."""
    if not is_dev_mode():
        raise HTTPException(status_code=404, detail="Not available outside local dev deploy")
    return build_dev_stack_payload()
