"""Validate internal post-login redirect paths (prevent open redirects)."""

from __future__ import annotations

_MAX_RETURN_TO_LEN = 512


def sanitize_return_to(raw: str | None) -> str | None:
    """Return a safe relative path starting with '/', or None if unsafe/empty."""
    value = (raw or "").strip()
    if not value or len(value) > _MAX_RETURN_TO_LEN:
        return None
    if not value.startswith("/") or value.startswith("//"):
        return None
    if "\\" in value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    path_only = value.split("?", 1)[0].split("#", 1)[0]
    if "://" in path_only or path_only.startswith("/login"):
        return None
    return value
