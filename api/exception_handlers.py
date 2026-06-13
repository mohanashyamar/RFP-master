"""Register kernel exception → HTTP response mappings on the FastAPI app."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from api.safe_errors import ACCESS_DENIED_DETAIL
from local_rag.db.errors import ConcurrentUpdateError
from local_rag.ingest.errors import DimensionMismatch, IngestBusy
from local_rag.ingest.index_persist import IngestConfigError
from local_rag.logger import log
from local_rag.models.errors import ModelIntegrityError
from local_rag.project.errors import ManifestVersionTooNew
from local_rag.security.document_acl import AclResolutionError
from local_rag.workspace.access import AccessDeniedError


def register_api_exception_handlers(app: FastAPI) -> None:
    """Attach typed handlers for kernel exceptions raised through HTTP routes."""

    @app.exception_handler(AccessDeniedError)
    async def _access_denied_handler(_request: Request, exc: AccessDeniedError) -> JSONResponse:
        log.warning("[security] Access denied: %s", exc)
        return JSONResponse(status_code=403, content={"detail": ACCESS_DENIED_DETAIL})

    @app.exception_handler(ConcurrentUpdateError)
    async def _concurrent_update_handler(_request: Request, exc: ConcurrentUpdateError) -> JSONResponse:
        log.warning("Concurrent update rejected: %s", exc)
        return JSONResponse(
            status_code=409,
            content={"detail": "Concurrent modification detected. Please retry."},
        )

    @app.exception_handler(ManifestVersionTooNew)
    async def _manifest_version_handler(_request: Request, exc: ManifestVersionTooNew) -> JSONResponse:
        log.warning("Unsupported manifest version: %s", exc)
        return JSONResponse(
            status_code=400,
            content={"detail": "Project manifest version is not supported by this server version."},
        )

    @app.exception_handler(ModelIntegrityError)
    async def _model_integrity_handler(_request: Request, exc: ModelIntegrityError) -> JSONResponse:
        log.error("Model integrity failure: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"detail": "Model integrity verification failed. Service temporarily unavailable."},
        )

    @app.exception_handler(IngestConfigError)
    async def _ingest_config_handler(_request: Request, exc: IngestConfigError) -> JSONResponse:
        log.warning("Ingest configuration error: %s", exc)
        return JSONResponse(status_code=400, content={"detail": "Ingest configuration is invalid."})

    @app.exception_handler(IngestBusy)
    async def _ingest_busy_handler(_request: Request, exc: IngestBusy) -> JSONResponse:
        log.info("Ingest busy: %s", exc)
        return JSONResponse(status_code=409, content={"detail": "Ingest already running for this project."})

    @app.exception_handler(DimensionMismatch)
    async def _dimension_mismatch_handler(_request: Request, exc: DimensionMismatch) -> JSONResponse:
        log.warning("Embedding dimension mismatch: %s", exc)
        return JSONResponse(
            status_code=409,
            content={
                "detail": (
                    "Embedding model dimension does not match the index. "
                    "Re-run ingest with clean_first=true."
                ),
                "code": "DIMENSION_MISMATCH",
            },
        )

    @app.exception_handler(AclResolutionError)
    async def _acl_resolution_handler(_request: Request, exc: AclResolutionError) -> JSONResponse:
        message = str(exc).lower()
        log.warning("ACL resolution error: %s", exc)
        if "config" in message or "misconfigured" in message:
            return JSONResponse(
                status_code=503,
                content={"detail": "Document access control is misconfigured."},
            )
        return JSONResponse(status_code=403, content={"detail": ACCESS_DENIED_DETAIL})
