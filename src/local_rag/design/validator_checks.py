"""Helper checks for RAG Builder design validation."""

from __future__ import annotations

import os

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.design.schema import MODEL_SOURCES, VECTOR_PROVIDERS
from local_rag.project.manifest import validate_project_id

_DEFAULT_MODEL_BLOCKS = ("embedding_default", "rerank_default")
_OVERRIDE_MODEL_KEYS = ("embedding", "rerank")


def validate_vector_store(vector_store: dict | None, issues: list[CompatibilityIssue]) -> None:
    vs = vector_store or {}
    provider = str(vs.get("provider", "chroma")).lower()
    if provider not in VECTOR_PROVIDERS:
        issues.append(CompatibilityIssue(
            code="DESIGN_UNKNOWN_VECTOR_STORE",
            severity="block",
            message=f"Unknown vector store provider: {provider}",
            remediation="Use chroma, pgvector, or qdrant.",
        ))
        return
    if provider == "pgvector" and not os.getenv("PGVECTOR_DSN", "").strip():
        issues.append(CompatibilityIssue(
            code="DESIGN_PGVECTOR_NO_DSN",
            severity="block",
            message="pgvector backend requires PGVECTOR_DSN.",
            remediation="Set PGVECTOR_DSN and run alembic_vector migrations.",
        ))
    if provider == "qdrant" and not os.getenv("QDRANT_URL", "").strip():
        issues.append(CompatibilityIssue(
            code="DESIGN_QDRANT_NO_URL",
            severity="block",
            message="Qdrant backend requires QDRANT_URL.",
            remediation="Set QDRANT_URL to your Qdrant cluster endpoint.",
        ))


def validate_structure_block(structure: dict, issues: list[CompatibilityIssue]) -> None:
    nodes = structure.get("nodes") or []
    library_types = set(structure.get("library_types") or ["library"])
    if not nodes:
        issues.append(CompatibilityIssue(
            code="DESIGN_EMPTY_STRUCTURE",
            severity="warn",
            message="Structure has no nodes yet.",
            remediation="Add organization and library nodes in the Structure block.",
        ))
    validate_structure_nodes(nodes, library_types, issues)


def validate_default_model_blocks(blocks: dict, issues: list[CompatibilityIssue]) -> None:
    for key in _DEFAULT_MODEL_BLOCKS:
        block = blocks.get(key) or {}
        if not block.get("model_id"):
            continue
        src = str(block.get("source", "offline_catalog"))
        if src in MODEL_SOURCES:
            continue
        issues.append(CompatibilityIssue(
            code="DESIGN_INVALID_MODEL_SOURCE",
            severity="block",
            message=f"Invalid model source for {key}: {src}",
            remediation="Use offline_catalog or provider.",
        ))


def _index_structure_nodes(nodes: list) -> dict[str, dict]:
    by_id: dict[str, dict] = {}
    for raw in nodes:
        if not isinstance(raw, dict):
            continue
        nid = str(raw.get("id", ""))
        if nid:
            by_id[nid] = raw
    return by_id


def _validate_structure_roots(nodes: list, issues: list[CompatibilityIssue]) -> None:
    roots = [n for n in nodes if isinstance(n, dict) and not n.get("parent_id")]
    if len(roots) <= 1:
        return
    issues.append(CompatibilityIssue(
        code="DESIGN_MULTIPLE_ROOTS",
        severity="block",
        message="Structure has more than one root node.",
        remediation="Use a single root node.",
    ))


def validate_structure_nodes(
    nodes: list,
    library_types: set[str],
    issues: list[CompatibilityIssue],
) -> None:
    by_id = _index_structure_nodes(nodes)
    _validate_structure_roots(nodes, issues)
    seen_pids: set[str] = set()
    for raw in nodes:
        if not isinstance(raw, dict):
            continue
        _validate_library_binding(raw, library_types, seen_pids, issues)
        _validate_parent_link(raw, by_id, issues)


def _validate_library_binding(
    raw: dict,
    library_types: set[str],
    seen_pids: set[str],
    issues: list[CompatibilityIssue],
) -> None:
    ntype = str(raw.get("type", ""))
    if ntype not in library_types:
        return
    pid = raw.get("project_id")
    if not pid:
        issues.append(CompatibilityIssue(
            code="DESIGN_LIBRARY_NO_PROJECT",
            severity="block",
            message=f"Library node {raw.get('display_name')} needs a project binding.",
            remediation="Assign a unique library id.",
        ))
        return
    pid_str = str(pid)
    if pid_str in seen_pids:
        issues.append(CompatibilityIssue(
            code="DESIGN_DUPLICATE_PROJECT",
            severity="block",
            message=f"Duplicate library project_id: {pid_str}",
            remediation="Each library must have a unique id.",
        ))
        return
    seen_pids.add(pid_str)
    try:
        validate_project_id(pid_str)
    except ValueError as exc:
        issues.append(CompatibilityIssue(
            code="DESIGN_INVALID_PROJECT_ID",
            severity="block",
            message=str(exc),
            remediation="Use lowercase alphanumeric ids.",
        ))


def _validate_parent_link(
    raw: dict,
    by_id: dict[str, dict],
    issues: list[CompatibilityIssue],
) -> None:
    parent_id = raw.get("parent_id")
    if parent_id and str(parent_id) not in by_id:
        issues.append(CompatibilityIssue(
            code="DESIGN_ORPHAN_NODE",
            severity="block",
            message=f"Node {raw.get('id')} has missing parent.",
            remediation="Fix parent links in the structure block.",
        ))


def validate_library_project_id(project_id: str | None, issues: list[CompatibilityIssue]) -> None:
    if not project_id:
        issues.append(CompatibilityIssue(
            code="DESIGN_NO_PROJECT_ID",
            severity="block",
            message="Library design has no project_id.",
            remediation="Set project_id on the library design.",
        ))
        return
    try:
        validate_project_id(project_id)
    except ValueError as exc:
        issues.append(CompatibilityIssue(
            code="DESIGN_INVALID_PROJECT_ID",
            severity="block",
            message=str(exc),
            remediation="Use a valid project id slug.",
        ))


def _model_override_entry(overrides: dict | None, key: str) -> dict | None:
    override = (overrides or {}).get(key)
    if not isinstance(override, dict):
        return None
    if not override.get("model_id"):
        return None
    return override


def validate_model_overrides(overrides: dict | None, issues: list[CompatibilityIssue]) -> None:
    for key in _OVERRIDE_MODEL_KEYS:
        override = _model_override_entry(overrides, key)
        if override is None:
            continue
        src = str(override.get("source", "offline_catalog"))
        if src in MODEL_SOURCES:
            continue
        issues.append(CompatibilityIssue(
            code="DESIGN_INVALID_OVERRIDE_SOURCE",
            severity="block",
            message=f"Invalid source on {key} override.",
            remediation="Use offline_catalog or provider.",
        ))


def append_platform_blocking_issues(
    platform_issues: list[CompatibilityIssue],
    issues: list[CompatibilityIssue],
) -> None:
    blocking = [issue for issue in platform_issues if issue.severity == "block"]
    if not blocking:
        return
    issues.append(CompatibilityIssue(
        code="DESIGN_PLATFORM_INVALID",
        severity="block",
        message="Platform design has blocking issues.",
        remediation="Fix the platform builder first.",
    ))
