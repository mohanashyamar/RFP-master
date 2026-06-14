"""Shared optimistic-concurrency helpers for builder design routes."""

from __future__ import annotations

from typing import Any

from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.design.versioning import (
    bump_design_version,
    check_version_conflict,
    resolve_expected_version,
)


def apply_design_version_for_save[T: LibraryDesign | PlatformDesign](
    stored: T,
    incoming: T,
    *,
    if_match: str | None,
    force: bool = False,
) -> T:
    expected = resolve_expected_version(
        if_match=if_match,
        body_version=int(incoming.design_version),
    )
    check_version_conflict(stored.design_version, expected, force=force)
    incoming.design_version = bump_design_version(stored.design_version)
    return incoming


def design_conflict_detail[T: LibraryDesign | PlatformDesign](
    stored: T,
    expected_version: int | None,
) -> dict[str, Any]:
    return {
        "stored_version": int(stored.design_version),
        "expected_version": expected_version,
        "design": stored.to_dict(),
    }
