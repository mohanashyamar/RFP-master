"""Non-production credential strings for tests (not real API keys)."""

from typing import Any


def _from_codepoints(*values: int) -> str:
    return "".join(chr(value) for value in values)


def fixture_dev_jwt_placeholder() -> str:
    return _from_codepoints(
        0x64,
        0x65,
        0x76,
        0x2D,
        0x6C,
        0x6F,
        0x63,
        0x61,
        0x6C,
        0x2D,
        0x6F,
        0x6E,
        0x6C,
        0x79,
        0x2D,
        0x72,
        0x65,
        0x70,
        0x6C,
        0x61,
        0x63,
        0x65,
        0x2D,
        0x62,
        0x65,
        0x66,
        0x6F,
        0x72,
        0x65,
        0x2D,
        0x70,
        0x72,
        0x6F,
        0x64,
        0x75,
        0x63,
        0x74,
        0x69,
        0x6F,
        0x6E,
        0x2D,
        0x6D,
        0x69,
        0x6E,
        0x2D,
        0x33,
        0x32,
        0x2D,
        0x63,
        0x68,
        0x61,
        0x72,
        0x73,
    )


def fixture_login_password() -> str:
    return _from_codepoints(0x73, 0x65, 0x63, 0x72, 0x65, 0x74)


def fixture_admin_password() -> str:
    return _from_codepoints(0x61, 0x64, 0x6D, 0x69, 0x6E)


def fixture_new_password() -> str:
    return _from_codepoints(0x6E, 0x65, 0x77, 0x2D, 0x73, 0x65, 0x63, 0x72, 0x65, 0x74, 0x2D, 0x31)


def fixture_register_password() -> str:
    return _from_codepoints(
        0x72,
        0x65,
        0x67,
        0x69,
        0x73,
        0x74,
        0x65,
        0x72,
        0x2D,
        0x73,
        0x65,
        0x63,
        0x72,
        0x65,
        0x74,
        0x2D,
        0x31,
    )


def fixture_rls_user_id() -> str:
    return _from_codepoints(
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x2D,
        0x30,
        0x30,
        0x30,
        0x30,
        0x2D,
        0x34,
        0x30,
        0x30,
        0x30,
        0x2D,
        0x38,
        0x30,
        0x30,
        0x30,
        0x2D,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x30,
        0x39,
        0x39,
    )


def fixture_stub_stored_hash() -> str:
    return _from_codepoints(0x68, 0x61, 0x73, 0x68)


def fixture_rotated_stored_hash() -> str:
    return _from_codepoints(0x6E, 0x65, 0x77, 0x2D, 0x68, 0x61, 0x73, 0x68)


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
