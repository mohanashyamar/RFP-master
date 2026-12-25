"""Block mutating requests from trial sessions."""

from __future__ import annotations

import re

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from local_rag.security.request_principal import get_request_principal
from local_rag.security.trial_access import is_trial_principal

TRIAL_READ_ONLY_DETAIL = (
    "This trial session is read-only. You can search the sample documents and "
    "open citations, but you cannot upload, delete, or change settings. "
    "Sign in with your own account to make changes."
)

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_ALLOWED_POST_PATHS = frozenset(
    {
        "/api/auth/logout",
        "/api/auth/refresh",
        "/api/search",
        "/api/generate",
        "/api/generate/stream",
    }
)
# Read-only retrieval/answer POSTs, including the dedicated agentic multi-hop query.
_PROJECT_READ_POST = re.compile(
    r"^/api/projects/[^/]+/(search|generate|generate/stream|test-search|agentic/query)$"
)
_ORG_READ_POST = re.compile(
    r"^/api/organizations/[^/]+/(query|query/stream|search|generate|generate/stream)$"
)


def trial_request_allowed(method: str, path: str) -> bool:
    verb = (method or "").upper()
    if verb in _SAFE_METHODS:
        return True
    if verb != "POST":
        return False
    if path in _ALLOWED_POST_PATHS:
        return True
    return bool(_PROJECT_READ_POST.fullmatch(path) or _ORG_READ_POST.fullmatch(path))


class TrialReadonlyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        principal = get_request_principal()
        if principal is not None and is_trial_principal(principal):
            if not trial_request_allowed(request.method, request.url.path):
                return JSONResponse(
                    status_code=403,
                    content={"detail": TRIAL_READ_ONLY_DETAIL},
                )
        return await call_next(request)
