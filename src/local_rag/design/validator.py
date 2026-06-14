"""Validate RAG Builder design graphs."""

from __future__ import annotations

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.design.schema import LibraryDesign, PlatformDesign
from local_rag.design.validator_checks import (
    append_platform_blocking_issues,
    validate_default_model_blocks,
    validate_library_project_id,
    validate_model_overrides,
    validate_structure_block,
    validate_vector_store,
)
from local_rag.design.pipeline_topology import validate_pipeline_topology


def validate_platform_design(design: PlatformDesign) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    blocks = design.blocks
    validate_vector_store(blocks.get("vector_store"), issues)
    validate_structure_block(blocks.get("structure") or {}, issues)
    validate_default_model_blocks(blocks, issues)
    from local_rag.design.model_readiness import validate_platform_model_readiness

    issues.extend(validate_platform_model_readiness(blocks))
    return issues


def validate_library_design(
    design: LibraryDesign,
    platform: PlatformDesign | None = None,
) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    validate_library_project_id(design.project_id, issues)
    validate_model_overrides(design.overrides, issues)
    issues.extend(validate_pipeline_topology(design))
    if platform is not None:
        append_platform_blocking_issues(validate_platform_design(platform), issues)
    return issues
