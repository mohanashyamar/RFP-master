"""Non-production credential strings for tests (not real API keys)."""

from typing import Any


def fixture_api_key(label: str = "default") -> str:
    return f"pytest-fixture-key-{label}"


def fixture_header_api_key() -> str:
    return "pytest-fixture-header-key"


def upsert_test_credential_fields(
    *,
    label: str,
    provider: str,
    key_label: str,
    **extra: Any,
) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "label": label,
        "provider": provider,
        "api_key": fixture_api_key(key_label),
    }
    fields.update(extra)
    return fields
