"""Path traversal guards on ingest/bench delete routes."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from api.services.upload import assert_safe_filename


def test_assert_safe_filename_accepts_basename() -> None:
    assert assert_safe_filename("report.pdf") == "report.pdf"


@pytest.mark.parametrize(
    "bad",
    ["../.env", "..\\secret.txt", "foo/bar.pdf", ".", ".."],
)
def test_assert_safe_filename_rejects_traversal(bad: str) -> None:
    with pytest.raises(HTTPException) as exc_info:
        assert_safe_filename(bad)
    assert exc_info.value.status_code == 400
