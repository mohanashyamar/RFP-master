"""Library design request body validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from api.builder_schemas import LibraryDesignBody


def test_library_design_body_requires_project_id() -> None:
    with pytest.raises(ValidationError):
        LibraryDesignBody.model_validate({"design": {"blocks": {}, "canvas": {"nodes": [], "edges": []}}})


def test_library_design_body_accepts_minimal_valid_design() -> None:
    body = LibraryDesignBody.model_validate(
        {
            "design": {
                "project_id": "lib-a",
                "blocks": {},
                "canvas": {"nodes": [], "edges": []},
            },
        },
    )
    assert body.design["project_id"] == "lib-a"


def test_library_design_body_rejects_invalid_canvas_type() -> None:
    with pytest.raises(ValidationError):
        LibraryDesignBody.model_validate(
            {
                "design": {
                    "project_id": "lib-a",
                    "canvas": "not-an-object",
                },
            },
        )
