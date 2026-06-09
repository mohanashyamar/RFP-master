"""Request-scoped authenticated principal for RBAC and document ACL."""

from __future__ import annotations

import contextvars
from dataclasses import dataclass


@dataclass(frozen=True)
class RequestPrincipal:
    user_id: str
    is_platform_admin: bool = False
    email: str = ""


_principal_var: contextvars.ContextVar[RequestPrincipal | None] = contextvars.ContextVar(
    "request_principal",
    default=None,
)


def bind_request_principal(principal: RequestPrincipal | None) -> contextvars.Token:
    return _principal_var.set(principal)


def reset_request_principal(token: contextvars.Token) -> None:
    _principal_var.reset(token)


def get_request_principal() -> RequestPrincipal | None:
    return _principal_var.get()


def principal_id() -> str | None:
    current = get_request_principal()
    if current is None:
        return None
    return current.user_id
