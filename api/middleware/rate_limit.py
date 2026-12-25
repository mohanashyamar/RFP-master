"""API rate limiting middleware."""

from __future__ import annotations

import hashlib

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from api.deps.client_ip import resolve_client_ip
from api.errors import ErrorCode, problem_detail
from local_rag.logger import log
from local_rag.security.api_key_registry import resolve_api_key_from_headers
from local_rag.security.rate_limit.policy import RateLimitPolicyKind, rate_limit_enabled
from local_rag.security.rate_limit.service import check_rate_limit_async

_RATE_LIMIT_EXEMPT_PATHS = frozenset(
    {
        "/api/health",
        "/api/health/live",
        "/api/health/ready",
        "/api/status",
    }
)


def _rate_limit_identity(request: Request) -> str:
    api_key = resolve_api_key_from_headers(request.headers)
    if api_key:
        return f"key:{api_key}"
    authorization = (request.headers.get("authorization") or "").strip()
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return f"bearer:{token}"
    return f"ip:{resolve_client_ip(request)}"


def _org_id_from_verified_auth(request: Request) -> str | None:
    from local_rag.org.context import get_active_org_id
    from local_rag.security.request_principal import get_request_principal

    active_org = (get_active_org_id() or "").strip()
    if active_org:
        return active_org
    state_org = getattr(request.state, "org_id", None)
    if state_org and str(state_org).strip():
        return str(state_org).strip()
    principal = get_request_principal()
    if principal is not None:
        p_org = getattr(principal, "org_id", None)
        if p_org and str(p_org).strip():
            return str(p_org).strip()
        p_orgs = getattr(principal, "org_ids", None) or ()
        if len(p_orgs) == 1 and str(p_orgs[0]).strip():
            return str(p_orgs[0]).strip()
    authorization = (request.headers.get("authorization") or "").strip()
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            try:
                from local_rag.security.jwt_auth import decode_access_token

                claims = decode_access_token(token)
                claim_org = str(claims.get("org_id") or "").strip()
                if claim_org:
                    return claim_org
            except Exception:
                pass
    return None


def _org_id_from_request(request: Request) -> str | None:
    header = (request.headers.get("x-org-id") or "").strip()
    if header:
        return header
    parts = request.url.path.strip("/").split("/")
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "organizations":
        oid = parts[2].strip()
        if oid:
            return oid
    return _org_id_from_verified_auth(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path.rstrip("/") or "/"
        if (
            not rate_limit_enabled()
            or not request.url.path.startswith("/api")
            or path in _RATE_LIMIT_EXEMPT_PATHS
        ):
            return await call_next(request)
        bucket = hashlib.sha256(_rate_limit_identity(request).encode("utf-8")).hexdigest()[:24]
        org_id = _org_id_from_request(request)
        result = await check_rate_limit_async(
            kind=RateLimitPolicyKind.GENERAL,
            bucket_key=bucket,
            org_id=org_id,
        )
        if result.unavailable:
            log.error(
                "Rate limit backend unavailable path=%s bucket=%s",
                request.url.path,
                bucket,
            )
            return JSONResponse(
                status_code=503,
                content=problem_detail(
                    code=ErrorCode.SERVICE_UNAVAILABLE,
                    detail="Rate limiting is temporarily unavailable.",
                ),
            )
        if result.limited:
            log.warning(
                "Rate limit exceeded ip=%s path=%s bucket=%s",
                resolve_client_ip(request),
                request.url.path,
                bucket,
            )
            return JSONResponse(
                status_code=429,
                content=problem_detail(
                    code=ErrorCode.RATE_LIMIT_EXCEEDED,
                    detail="Rate limit exceeded.",
                ),
            )
        return await call_next(request)
