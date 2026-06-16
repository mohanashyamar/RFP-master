"""OpenAPI response metadata for documented HTTPException raises."""

from __future__ import annotations

from typing import Any

from api.constants import DOCUMENT_TYPE_NOT_FOUND


def _response(description: str) -> dict[str, Any]:
    return {"description": description}


RESPONSE_400 = {400: _response("Invalid request or validation failed")}
RESPONSE_401 = {401: _response("Unauthorized")}
RESPONSE_403 = {403: _response("Forbidden")}
RESPONSE_429 = {429: _response("Too many requests")}
RESPONSE_404 = {404: _response("Resource not found")}
RESPONSE_409 = {409: _response("Conflict with current state")}
RESPONSE_410 = {410: _response("Endpoint removed or requires client migration")}
RESPONSE_413 = {413: _response("Upload payload too large")}
RESPONSE_415 = {415: _response("Unsupported media type")}
RESPONSE_422 = {422: _response("Unprocessable entity")}
RESPONSE_500 = {500: _response("Internal server error")}
RESPONSE_501 = {501: _response("Not implemented")}
RESPONSE_502 = {502: _response("Upstream provider error")}
RESPONSE_503 = {503: _response("Service unavailable or not ready")}


def merge_responses(*parts: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Merge OpenAPI response maps (later entries override same status code)."""
    merged: dict[int, dict[str, Any]] = {}
    for part in parts:
        merged.update(part)
    return merged


RESPONSE_ORG_POSTGRES = merge_responses(RESPONSE_501, RESPONSE_400)
RESPONSE_DOCUMENT_TYPE_NOT_FOUND = {404: _response(DOCUMENT_TYPE_NOT_FOUND)}
RESPONSE_ORG_POSTGRES_ADMIN = merge_responses(RESPONSE_501, RESPONSE_400, RESPONSE_403)
RESPONSE_MODEL_CATALOG = merge_responses(RESPONSE_503, RESPONSE_400, RESPONSE_409, RESPONSE_404, RESPONSE_502)
RESPONSE_MODEL_CATALOG_PUBLIC = merge_responses(RESPONSE_503, RESPONSE_400)
RESPONSE_VECTOR_DB_ADMIN = merge_responses(RESPONSE_503, RESPONSE_400, RESPONSE_404)
