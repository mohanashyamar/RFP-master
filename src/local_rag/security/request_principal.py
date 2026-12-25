"""Request-scoped authenticated principal for RBAC and document ACL."""

from __future__ import annotations

import contextvars
from collections.abc import Mapping
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class RequestPrincipal:
    user_id: str
    is_platform_admin: bool = False
    email: str = ""
    role: str = ""
    roles: tuple[str, ...] = ()
    org_roles: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "role", str(self.role or "").strip().lower())
        object.__setattr__(
            self,
            "roles",
            tuple(dict.fromkeys(str(r).strip().lower() for r in self.roles if str(r).strip())),
        )
        object.__setattr__(self, "org_roles", _normalize_org_roles(self.org_roles))

    def org_role_map(self) -> dict[str, str]:
        return dict(self.org_roles)

    def roles_for_org(self, org_id: str | None) -> frozenset[str]:
        """Roles this principal holds in ``org_id`` (never roles granted only in other orgs)."""
        found: set[str] = set()
        if self.role:
            found.add(self.role)
        found.update(self.roles)
        oid = (org_id or "").strip()
        mapping = self.org_role_map()
        if oid and oid in mapping:
            found.add(mapping[oid])
        return frozenset(found)


def _normalize_org_roles(
    raw: Mapping[str, str] | tuple[tuple[str, str], ...] | None,
) -> tuple[tuple[str, str], ...]:
    items = raw.items() if isinstance(raw, Mapping) else (raw or ())
    normalized = {
        str(org).strip(): str(role).strip().lower()
        for org, role in items
        if str(org).strip() and str(role).strip()
    }
    return tuple(sorted(normalized.items()))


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


def principal_from_org_roles(
    *,
    user_id: str,
    org_roles: Mapping[str, str] | None,
    is_platform_admin: bool = False,
    email: str = "",
) -> RequestPrincipal:
    """Build a principal carrying the caller's per-organization roles."""
    return RequestPrincipal(
        user_id=user_id,
        is_platform_admin=is_platform_admin,
        email=email,
        org_roles=_normalize_org_roles(org_roles),
    )


def with_org_roles(
    principal: RequestPrincipal,
    org_roles: Mapping[str, str] | None,
) -> RequestPrincipal:
    return replace(principal, org_roles=_normalize_org_roles(org_roles))


def principal_id() -> str | None:
    current = get_request_principal()
    if current is None:
        return None
    return current.user_id
