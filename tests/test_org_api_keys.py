"""Org self-service API key helpers."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.security.postgres_api_keys import (
    api_key_belongs_to_org,
    insert_org_api_key,
    list_org_api_key_rows,
    revoke_org_api_key_by_id,
)


def test_insert_org_api_key_passes_role_to_sync() -> None:
    with patch("local_rag.security.postgres_api_keys.insert_api_key", return_value=(42, "hash")) as mock_insert:
        key_id, key_hash = insert_org_api_key(
            "secret",
            "acme",
            role="readonly",
            label="ci",
        )
    assert key_id == 42
    assert key_hash == "hash"
    mock_insert.assert_called_once()
    kwargs = mock_insert.call_args.kwargs
    assert kwargs["org_roles"] == {"acme": "readonly"}
    assert mock_insert.call_args.args[1] == ["acme"]


def test_api_key_belongs_to_org_false_when_missing() -> None:
    with patch("local_rag.security.postgres_api_keys.get_postgres_connection") as mock_conn:
        mock_conn.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = None
        with patch("local_rag.security.postgres_api_keys.ensure_schema"):
            with patch("local_rag.security.postgres_api_keys.is_postgres_store_enabled", return_value=True):
                assert api_key_belongs_to_org(1, "acme") is False


def test_revoke_org_api_key_by_id_checks_membership() -> None:
    with patch(
        "local_rag.security.postgres_api_keys.api_key_belongs_to_org",
        return_value=False,
    ):
        assert revoke_org_api_key_by_id(9, "acme") is False


def test_list_org_api_key_rows_empty_org() -> None:
    assert list_org_api_key_rows("") == []
