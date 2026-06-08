"""Unit tests for password hashing helpers."""

from __future__ import annotations

from local_rag.security.password import (
    hash_password,
    verify_password,
    verify_password_or_dummy,
)


def test_hash_and_verify_password_roundtrip() -> None:
    hashed = hash_password("secret-pass")
    assert verify_password("secret-pass", hashed) is True
    assert verify_password("wrong-pass", hashed) is False


def test_verify_password_or_dummy_miss_uses_dummy_hash() -> None:
    assert verify_password_or_dummy("any-password", None) is False


def test_verify_password_or_dummy_hit() -> None:
    hashed = hash_password("user-password")
    assert verify_password_or_dummy("user-password", hashed) is True
