"""OpenAPI response metadata for model-manager HTTPException raises."""

from __future__ import annotations

from typing import Any


def _response(description: str) -> dict[str, Any]:
    return {"description": description}


RESPONSE_400 = {400: _response("Invalid request")}
RESPONSE_404 = {404: _response("Resource not found")}
RESPONSE_502 = {502: _response("Upstream provider error")}


def merge_responses(*parts: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
    merged: dict[int, dict[str, Any]] = {}
    for part in parts:
        merged.update(part)
    return merged
