"""API v1 aliases (additive; legacy /api/* remains supported)."""

from __future__ import annotations

from fastapi import APIRouter

from api.routes.health import health, status

router = APIRouter(prefix="/api/v1", tags=["v1"])

router.add_api_route("/health", health, methods=["GET"])
router.add_api_route("/status", status, methods=["GET"])
