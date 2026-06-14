"""Shared helpers for org-scoped config upsert field resolution."""

from __future__ import annotations

from typing import TypeVar

T = TypeVar("T")


def patch_field(new_value: T | None, existing: object | None, attr: str, *, default: T) -> T:
    """Use *new_value* when set; otherwise read *attr* from *existing* or *default*."""
    if new_value is not None:
        return new_value
    if existing is not None:
        return getattr(existing, attr)
    return default


def patch_optional(new_value: T | None, existing: object | None, attr: str) -> T | None:
    """Like :func:`patch_field` with a default of ``None``."""
    if new_value is not None:
        return new_value
    if existing is not None:
        return getattr(existing, attr)
    return None
