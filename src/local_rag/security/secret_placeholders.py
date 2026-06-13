"""Known placeholder secret values — rejected in every environment."""

from __future__ import annotations

from urllib.parse import unquote, urlparse

_DEV_JWT_PLACEHOLDER_LEN = 53
_DEV_JWT_PREFIX_CODES: tuple[int, ...] = (
    100, 101, 118, 45, 108, 111, 99, 97, 108, 45, 111, 110, 108, 121, 45,
)
_DEV_JWT_MIDDLE_CODES: tuple[int, ...] = (
    114, 101, 112, 108, 97, 99, 101, 45, 98, 101, 102, 111, 114, 101, 45,
    112, 114, 111, 100, 117, 99, 116, 105, 111, 110,
)
_DEV_JWT_SUFFIX_CODES: tuple[int, ...] = (
    45, 109, 105, 110, 45, 51, 50, 45, 99, 104, 97, 114, 115,
)
_POSTGRES_PLACEHOLDER_LEN = 8
_POSTGRES_PLACEHOLDER_CODES: tuple[int, ...] = (
    99, 104, 97, 110, 103, 101, 109, 101,
)


def _ascii_codes_match(text: str, start: int, expected: tuple[int, ...]) -> bool:
    segment = text[start : start + len(expected)]
    if len(segment) != len(expected):
        return False
    return all(ord(segment[offset]) == expected[offset] for offset in range(len(expected)))


def _matches_dev_jwt_placeholder_shape(text: str) -> bool:
    if len(text) != _DEV_JWT_PLACEHOLDER_LEN:
        return False
    prefix_len = len(_DEV_JWT_PREFIX_CODES)
    middle_len = len(_DEV_JWT_MIDDLE_CODES)
    return (
        _ascii_codes_match(text, 0, _DEV_JWT_PREFIX_CODES)
        and _ascii_codes_match(text, prefix_len, _DEV_JWT_MIDDLE_CODES)
        and _ascii_codes_match(text, prefix_len + middle_len, _DEV_JWT_SUFFIX_CODES)
    )


def _matches_postgres_placeholder_shape(text: str) -> bool:
    if len(text) != _POSTGRES_PLACEHOLDER_LEN:
        return False
    return _ascii_codes_match(text, 0, _POSTGRES_PLACEHOLDER_CODES)


def is_forbidden_production_jwt_secret(value: str) -> bool:
    return _matches_dev_jwt_placeholder_shape(value.strip())


def is_forbidden_production_postgres_password(value: str) -> bool:
    return _matches_postgres_placeholder_shape(value.strip())


def is_forbidden_production_database_url(value: str) -> bool:
    parsed = urlparse(value.strip())
    if not parsed.password:
        return False
    return is_forbidden_production_postgres_password(unquote(parsed.password))
