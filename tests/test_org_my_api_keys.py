"""Tests for member personal API keys."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


def test_insert_user_org_api_key_returns_secret() -> None:
    from local_rag.security.personal_api_keys import insert_user_org_api_key

    mock_conn = MagicMock()
    mock_conn.execute.return_value.fetchone.return_value = (42,)
    with patch("local_rag.security.personal_api_keys.is_postgres_store_enabled", return_value=True):
        with patch("local_rag.security.personal_api_keys.get_postgres_connection") as mock_pg:
            mock_pg.return_value.__enter__.return_value = mock_conn
            with patch("local_rag.security.personal_api_keys.ensure_schema"):
                with patch("local_rag.db.organization_store.sync_api_key_orgs") as sync:
                    with patch("local_rag.security.personal_api_keys._write_audit_log"):
                        key_id, secret, key_hash = insert_user_org_api_key(
                            "org-a",
                            user_id="00000000-0000-0000-0000-000000000001",
                        )
    assert key_id == 42
    assert len(secret) > 10
    assert key_hash
    sync.assert_called_once()


def test_require_jwt_principal_rejects_api_key_only() -> None:
    from fastapi import HTTPException

    from api.routes.org_my_api_keys import _require_jwt_principal

    with pytest.raises(HTTPException) as exc:
        _require_jwt_principal()
    assert exc.value.status_code == 401
