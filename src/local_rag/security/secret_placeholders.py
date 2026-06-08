"""Known placeholder secret values — rejected in every environment."""

from __future__ import annotations

DEV_JWT_SECRET_KEY = "dev-local-only-replace-before-production-min-32-chars"
DEV_POSTGRES_PLACEHOLDER = "changeme"
DEV_BOOTSTRAP_ADMIN_PLACEHOLDER = "changeme-admin-secret"

_PROD_FORBIDDEN_JWT_VALUES: frozenset[str] = frozenset({DEV_JWT_SECRET_KEY})


def is_forbidden_production_jwt_secret(value: str) -> bool:
    return value.strip() in _PROD_FORBIDDEN_JWT_VALUES


def is_forbidden_production_postgres_password(value: str) -> bool:
    return value.strip() == DEV_POSTGRES_PLACEHOLDER


def is_forbidden_production_database_url(value: str) -> bool:
    return f":{DEV_POSTGRES_PLACEHOLDER}@" in value
