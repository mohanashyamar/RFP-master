"""Trial connection details must not create a personal MCP key."""

from __future__ import annotations

from unittest.mock import patch

from api.services.org_connection import _personal_mcp_key_details
from local_rag.security.request_principal import RequestPrincipal


def test_trial_connection_details_skip_personal_key_creation() -> None:
    principal = RequestPrincipal(
        user_id="trial-1",
        email="trial-" + ("a" * 32) + "@trial.invalid",
    )
    with (
        patch("local_rag.db.postgres.is_postgres_store_enabled", return_value=True),
        patch("local_rag.security.request_principal.get_request_principal", return_value=principal),
        patch(
            "local_rag.security.personal_api_keys.get_or_create_active_personal_key",
        ) as create_key,
    ):
        placeholder, note, key_id, secret = _personal_mcp_key_details("rag-studio-demo", "trial-1")

    create_key.assert_not_called()
    assert placeholder == "<SMARTD_API_KEY>"
    assert key_id is None
    assert secret is None
    assert note is not None
    assert "full account" in note
