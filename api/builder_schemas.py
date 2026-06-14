"""Pydantic schemas for builder / design routes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, field_validator

from local_rag.design.schema import LibraryDesign


class LibraryDesignBody(BaseModel):
    design: dict[str, Any]

    @field_validator("design")
    @classmethod
    def validate_design_shape(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise ValueError("design must be an object")
        canvas = value.get("canvas")
        if canvas is not None and not isinstance(canvas, dict):
            raise ValueError("design.canvas must be an object when present")
        blocks = value.get("blocks")
        if blocks is not None and not isinstance(blocks, dict):
            raise ValueError("design.blocks must be an object when present")
        overrides = value.get("overrides")
        if overrides is not None and not isinstance(overrides, dict):
            raise ValueError("design.overrides must be an object when present")
        try:
            parsed = LibraryDesign.from_dict(value)
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            raise ValueError(f"Invalid library design: {exc}") from exc
        if not str(parsed.project_id or "").strip():
            raise ValueError("design.project_id is required")
        return value
