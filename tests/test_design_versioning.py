"""Tests for design optimistic concurrency."""

from __future__ import annotations

import pytest

from local_rag.design.schema import LibraryDesign
from local_rag.design.versioning import (
    bump_design_version,
    check_version_conflict,
    format_design_etag,
    parse_if_match,
    resolve_expected_version,
)
from api.services.builder_design_version import apply_design_version_for_save


def test_format_and_parse_etag() -> None:
    assert format_design_etag(3) == 'W/"3"'
    assert parse_if_match('W/"3"') == 3
    assert parse_if_match("3") == 3


def test_resolve_expected_version_prefers_if_match() -> None:
    assert resolve_expected_version(if_match='W/"4"', body_version=2) == 4


def test_check_version_conflict_raises() -> None:
    with pytest.raises(ValueError):
        check_version_conflict(2, 1)


def test_apply_design_version_for_save_bumps() -> None:
    stored = LibraryDesign(project_id="lib-a", design_version=2)
    incoming = LibraryDesign(project_id="lib-a", design_version=2, blocks={"ingest": {}})
    result = apply_design_version_for_save(stored, incoming, if_match='W/"2"', force=False)
    assert result.design_version == 3


def test_apply_design_version_for_save_force_skips_check() -> None:
    stored = LibraryDesign(project_id="lib-a", design_version=5)
    incoming = LibraryDesign(project_id="lib-a", design_version=1)
    result = apply_design_version_for_save(stored, incoming, if_match='W/"1"', force=True)
    assert result.design_version == 6
