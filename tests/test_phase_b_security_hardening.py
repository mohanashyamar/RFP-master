"""Phase B security hardening — insecure mode, JWT org access, API key project ACL."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import HTTPException

from api.deps.api_key_scope import assert_caller_may_access_org
from local_rag.runtime.security_flags import (
    get_runtime_security_flags,
    log_insecure_api_warning_if_enabled,
    reset_runtime_security_flags_for_tests,
)
from local_rag.security.api_key_registry import (
    bind_request_api_key_org_roles,
    bind_request_api_key_scope,
    warn_platform_scoped_api_keys,
)
from local_rag.security.request_principal import (
    RequestPrincipal,
    bind_request_principal,
    reset_request_principal,
)
from local_rag.security.user_scope_cache import UserScopeSnapshot
from local_rag.workspace.access import AccessDeniedError, assert_project_write_access


def test_insecure_api_disabled_on_prod_deploy_without_ack(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.setenv("CONFIG_PROFILE", "test")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")
    monkeypatch.delenv("SMARTD_INSECURE_API_ACK", raising=False)
    assert get_runtime_security_flags().allow_insecure_api is False
    reset_runtime_security_flags_for_tests()


def test_insecure_api_enabled_on_prod_deploy_with_ack(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.setenv("CONFIG_PROFILE", "test")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")
    monkeypatch.setenv("SMARTD_INSECURE_API_ACK", "I_UNDERSTAND")
    assert get_runtime_security_flags().allow_insecure_api is True
    reset_runtime_security_flags_for_tests()


def test_insecure_api_enabled_on_dev_deploy_without_ack(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("CONFIG_PROFILE", "test")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")
    monkeypatch.delenv("SMARTD_INSECURE_API_ACK", raising=False)
    assert get_runtime_security_flags().allow_insecure_api is True
    reset_runtime_security_flags_for_tests()


def test_log_insecure_api_warning_emits_when_active(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")
    with patch("local_rag.logger.log.warning", autospec=True) as mock_warning:
        log_insecure_api_warning_if_enabled()
    mock_warning.assert_called_once()
    reset_runtime_security_flags_for_tests()


def test_warn_platform_scoped_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_API_KEYS", '{"k1": ["*"], "k2": ["org-a"]}')
    with patch("local_rag.logger.log.warning", autospec=True) as mock_warning:
        warn_platform_scoped_api_keys()
    mock_warning.assert_called_once()
    assert mock_warning.call_args[0][1] == 1


def test_assert_caller_may_access_org_requires_membership_when_principal_without_scope() -> None:
    principal = RequestPrincipal(user_id="user-1", is_platform_admin=False, email="u@example.com")
    token = bind_request_principal(principal)
    bind_request_api_key_scope(None)
    bind_request_api_key_org_roles(None)
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={},
        token_version=1,
    )
    try:
        with (
            patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot, autospec=True),
            patch("api.deps.api_key_scope.is_org_active", return_value=True, autospec=True),
        ):
            with pytest.raises(HTTPException) as exc:
                assert_caller_may_access_org("org-a")
        assert exc.value.status_code == 403
    finally:
        reset_request_principal(token)
        bind_request_api_key_scope(None)
        bind_request_api_key_org_roles(None)


def test_api_key_org_member_bypasses_node_write_acl() -> None:
    bind_request_api_key_scope(frozenset({"org-a"}))
    bind_request_api_key_org_roles({"org-a": "member"})
    try:
        with patch("local_rag.workspace.access.load_workspace", autospec=True) as mock_ws:
            node = type("Node", (), {"permissions": {"write": ["alice-only"]}, "id": "n1"})()
            manifest = type(
                "Ws",
                (),
                {
                    "node_by_id": lambda _self, _nid: node,
                },
            )()
            mock_ws.return_value = manifest
            with patch(
                "local_rag.workspace.access.structure_node_for_project",
                return_value=("org-a", "n1"),
                autospec=True,
            ):
                assert_project_write_access("lib-a")
    finally:
        bind_request_api_key_scope(None)
        bind_request_api_key_org_roles(None)


def test_jwt_without_node_grant_denied_for_restricted_write() -> None:
    principal = RequestPrincipal(user_id="bob", is_platform_admin=False, email="bob@example.com")
    bind_request_api_key_scope(None)
    bind_request_api_key_org_roles(None)
    with patch("local_rag.workspace.access.load_workspace", autospec=True) as mock_ws:
        node = type("Node", (), {"permissions": {"write": ["alice-only"]}, "id": "n1"})()
        manifest = type(
            "Ws",
            (),
            {
                "node_by_id": lambda _self, _nid: node,
            },
        )()
        mock_ws.return_value = manifest
        with patch(
            "local_rag.workspace.access.structure_node_for_project",
            return_value=("org-a", "n1"),
            autospec=True,
        ):
            with patch(
                "local_rag.workspace.access.get_request_principal",
                return_value=principal,
                autospec=True,
            ):
                with pytest.raises(AccessDeniedError):
                    assert_project_write_access("lib-a")
