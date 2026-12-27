"""Active organization context for API requests."""

from __future__ import annotations

import contextvars

_active_org_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "active_org_id",
    default=None,
)


def get_active_org_id() -> str | None:
    return _active_org_id.get()


def set_active_org_id(org_id: str | None) -> contextvars.Token[str | None]:
    return _active_org_id.set(org_id)


def reset_active_org_id(token: contextvars.Token[str | None]) -> None:
    try:
        _active_org_id.reset(token)
    except ValueError:
        _active_org_id.set(None)
