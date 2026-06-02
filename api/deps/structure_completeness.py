"""HTTP guards when organization structure has unplaced nodes."""

from __future__ import annotations

from fastapi import HTTPException

from local_rag.workspace.structure_completeness import org_structure_incomplete_message


def require_org_structure_complete(org_id: str) -> None:
    message = org_structure_incomplete_message(org_id)
    if message:
        raise HTTPException(status_code=400, detail=message)
