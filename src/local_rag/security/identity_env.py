"""Identity stack environment validation."""

from __future__ import annotations

import os

from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log
from local_rag.security.jwt_auth import is_jwt_configured
from local_rag.security.bootstrap_policy import bootstrap_env_violations
from local_rag.security.secret_placeholders import (
    is_forbidden_production_database_url,
    is_forbidden_production_jwt_secret,
    is_forbidden_production_postgres_password,
)


def _secret_violations() -> list[str]:
    violations: list[str] = []
    jwt_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not is_jwt_configured():
        violations.append(
            "JWT_SECRET_KEY is required (minimum 32 characters) when PROJECT_STORE=postgres."
        )
    elif is_forbidden_production_jwt_secret(jwt_secret):
        violations.append("JWT_SECRET_KEY must not use a known placeholder value.")
    postgres_password = os.getenv("POSTGRES_PASSWORD", "").strip()
    if postgres_password and is_forbidden_production_postgres_password(postgres_password):
        violations.append("POSTGRES_PASSWORD must not use the placeholder 'changeme'.")
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url and is_forbidden_production_database_url(database_url):
        violations.append("DATABASE_URL must not embed the placeholder Postgres password.")
    if os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip() or os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "").strip():
        violations.append(
            "BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD must be unset; "
            "use scripts/create_admin.py for the first admin user."
        )
    violations.extend(bootstrap_env_violations())
    return violations


def validate_identity_environment() -> None:
    """Fail fast when Postgres identity is misconfigured."""
    if not is_postgres_store_enabled():
        return
    violations = _secret_violations()
    if violations:
        for v in violations:
            log.error("[security] Identity environment violation: %s", v)
        raise RuntimeError(" ".join(violations))
