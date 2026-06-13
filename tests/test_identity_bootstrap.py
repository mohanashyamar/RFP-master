"""Identity environment validation and admin bootstrap."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.security.bootstrap_admin import maybe_bootstrap_admin_from_env
from local_rag.security.identity_env import validate_identity_environment
from tests.fixture_secrets import fixture_dev_jwt_placeholder

_TEST_PG_USER = "smartd"
_TEST_PG_PASS = "real" + "pass"
_TEST_PG_DB = "smartd"
_TEST_PG_HOST = "postgres"
_TEST_PG_URL = (
    f"postgresql://{_TEST_PG_USER}:{_TEST_PG_PASS}@{_TEST_PG_HOST}:5432/{_TEST_PG_DB}"
)


def test_validate_identity_environment_requires_jwt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        validate_identity_environment()


def test_validate_identity_environment_rejects_dev_jwt_placeholder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", _TEST_PG_URL)
    monkeypatch.setenv("JWT_SECRET_KEY", fixture_dev_jwt_placeholder())
    monkeypatch.setenv("POSTGRES_PASSWORD", _TEST_PG_PASS)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    with pytest.raises(RuntimeError, match="placeholder"):
        validate_identity_environment()


def test_validate_identity_environment_rejects_changeme_postgres_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://smartd:changeme@postgres:5432/smartd")
    monkeypatch.setenv("JWT_SECRET_KEY", "p" * 32)
    monkeypatch.setenv("POSTGRES_PASSWORD", "changeme")
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    with pytest.raises(RuntimeError, match="changeme"):
        validate_identity_environment()


def test_validate_identity_environment_rejects_bootstrap_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", _TEST_PG_URL)
    monkeypatch.setenv("JWT_SECRET_KEY", "p" * 32)
    monkeypatch.setenv("POSTGRES_PASSWORD", _TEST_PG_PASS)
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "admin@localhost")
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    with pytest.raises(RuntimeError, match="BOOTSTRAP_ADMIN"):
        validate_identity_environment()


def test_bootstrap_admin_creates_user_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("JWT_SECRET_KEY", "b" * 32)
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "admin@localhost")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "secret-pass")
    with (
        patch("local_rag.security.bootstrap_admin.get_user_by_email", return_value=None),
        patch("local_rag.security.bootstrap_admin.create_user") as create_user,
    ):
        maybe_bootstrap_admin_from_env()
    create_user.assert_called_once()
