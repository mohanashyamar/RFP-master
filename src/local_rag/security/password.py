"""Argon2 password hashing for user credentials."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_ph = PasswordHasher()
_dummy_hash: str | None = None


def _dummy_password_hash() -> str:
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = _ph.hash("__timing_safe_dummy__")
    return _dummy_hash


def hash_password(plain: str) -> str:
    return _ph.hash(plain.strip())


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, plain.strip())
    except VerifyMismatchError:
        return False


def verify_password_or_dummy(plain: str, hashed: str | None) -> bool:
    """Verify password; on missing user hash run dummy verify to reduce timing leaks."""
    target = hashed if hashed is not None else _dummy_password_hash()
    try:
        _ph.verify(target, plain.strip())
    except VerifyMismatchError:
        return False
    return hashed is not None
