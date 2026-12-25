"""Bundled common/breached password blocklist (NIST SP 800-63B-4)."""

from __future__ import annotations

import re

_COMMON_PASSWORDS: frozenset[str] = frozenset(
    {
        "password",
        "password1",
        "password123",
        "password1234",
        "password12345",
        "password123456",
        "password1234567",
        "passwordpassword",
        "p@ssword",
        "p@ssw0rd",
        "passw0rd",
        "12345678",
        "123456789",
        "1234567890",
        "123456789012345",
        "1234567890123456",
        "qwertyuiop",
        "qwerty123456",
        "qwertyuiop12345",
        "qwertyuiopasdfg",
        "letmein",
        "letmein12345678",
        "welcome",
        "welcome12345678",
        "admin",
        "admin123",
        "admin1234567890",
        "administrator",
        "administrator12",
        "administrator123",
        "changeme",
        "changeme1234567",
        "changemeplease!",
        "iloveyou",
        "iloveyou1234567",
        "sunshine",
        "princess",
        "football",
        "monkey123",
        "dragon123",
        "baseball",
        "trustno1",
        "superman",
        "batman123",
        "master123",
        "shadow123",
        "michael123",
        "jennifer",
        "abc12345",
        "abcdefgh",
        "abcdefghijklmno",
        "00000000",
        "000000000000000",
        "11111111",
        "111111111111111",
        "aaaaaaaa",
        "aaaaaaaaaaaaaaa",
        "ragstudio",
        "ragstudio123456",
        "smartd123456789",
        "nexusragplatform",
        "correcthorsebatterystaple",
        "testpassword123",
        "defaultpassword",
    }
)

_NORMALIZE_RE = re.compile(r"\s+")


def is_common_password(password: str) -> bool:
    """Return True if password matches a bundled common/breached password or trivial repetition."""
    raw = (password or "").strip()
    if not raw:
        return True
    lowered = raw.lower()
    collapsed = _NORMALIZE_RE.sub("", lowered)
    if lowered in _COMMON_PASSWORDS or collapsed in _COMMON_PASSWORDS:
        return True
    if len(set(collapsed)) <= 2:
        return True
    return False
