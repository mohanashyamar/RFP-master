"""Tests for bootstrap user provisioning policy."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from local_rag.security.bootstrap_policy import (
    bootstrap_env_violations,
    is_bootstrap_users_enabled,
    maybe_ensure_bootstrap_users,
)
from local_rag.security.identity_env import validate_identity_environment

_TEST_PG_USER = "smartd"
_TEST_PG_PASS = "real" + "pass"
_TEST_PG_DB = "smartd"
_TEST_PG_HOST = "postgres"
_TEST_PG_URL = (
    f"postgresql://{_TEST_PG_USER}:{_TEST_PG_PASS}@{_TEST_PG_HOST}:5432/{_TEST_PG_DB}"
)


def test_bootstrap_users_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.delenv("SMARTD_ENABLE_BOOTSTRAP_USERS", raising=False)
    assert is_bootstrap_users_enabled() is False


def test_bootstrap_users_enabled_only_in_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("SMARTD_ENABLE_BOOTSTRAP_USERS", "true")
    assert is_bootstrap_users_enabled() is True


def test_bootstrap_flag_rejected_on_prod_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.setenv("SMARTD_ENABLE_BOOTSTRAP_USERS", "true")
    violations = bootstrap_env_violations()
    assert violations
    assert "SMARTD_ENABLE_BOOTSTRAP_USERS" in violations[0]


def test_maybe_ensure_bootstrap_users_skips_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types
    from unittest.mock import MagicMock

    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.delenv("SMARTD_ENABLE_BOOTSTRAP_USERS", raising=False)
    stub = types.ModuleType("local_rag.security.bootstrap_users")
    stub.ensure_bootstrap_users = MagicMock()
    monkeypatch.setitem(sys.modules, "local_rag.security.bootstrap_users", stub)
    maybe_ensure_bootstrap_users()
    stub.ensure_bootstrap_users.assert_not_called()


def test_maybe_ensure_bootstrap_users_runs_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types
    from unittest.mock import MagicMock

    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("SMARTD_ENABLE_BOOTSTRAP_USERS", "true")
    stub = types.ModuleType("local_rag.security.bootstrap_users")
    stub.ensure_bootstrap_users = MagicMock()
    monkeypatch.setitem(sys.modules, "local_rag.security.bootstrap_users", stub)
    maybe_ensure_bootstrap_users()
    stub.ensure_bootstrap_users.assert_called_once()


def test_validate_identity_environment_rejects_bootstrap_on_prod(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", _TEST_PG_URL)
    monkeypatch.setenv("JWT_SECRET_KEY", "p" * 32)
    monkeypatch.setenv("POSTGRES_PASSWORD", _TEST_PG_PASS)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.setenv("SMARTD_ENABLE_BOOTSTRAP_USERS", "true")
    with pytest.raises(RuntimeError, match="SMARTD_ENABLE_BOOTSTRAP_USERS"):
        validate_identity_environment()
