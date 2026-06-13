"""Org-level role constants and validation."""

from __future__ import annotations

USER_ORG_ROLE_MEMBER = "member"
USER_ORG_ROLE_ADMIN = "org_admin"
USER_ORG_ROLES = frozenset({USER_ORG_ROLE_MEMBER, USER_ORG_ROLE_ADMIN})

API_KEY_ROLE_MEMBER = "member"
API_KEY_ROLE_READONLY = "readonly"
API_KEY_ROLES = frozenset({API_KEY_ROLE_MEMBER, API_KEY_ROLE_READONLY})


def normalize_user_org_role(role: str | None) -> str:
    value = (role or USER_ORG_ROLE_MEMBER).strip().lower()
    if value not in USER_ORG_ROLES:
        raise ValueError(f"Invalid user org role: {role!r}")
    return value


def normalize_api_key_role(role: str | None) -> str:
    value = (role or API_KEY_ROLE_MEMBER).strip().lower()
    if value not in API_KEY_ROLES:
        raise ValueError(f"Invalid API key org role: {role!r}")
    return value


def user_role_is_admin(role: str) -> bool:
    return role == USER_ORG_ROLE_ADMIN


def user_role_can_write(role: str) -> bool:
    return role in USER_ORG_ROLES


def api_key_role_can_write(role: str) -> bool:
    return role == API_KEY_ROLE_MEMBER
