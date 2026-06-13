"""Validate platform default models against catalog and model-server readiness."""

from __future__ import annotations

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.db.model_catalog_types import ModelClass, ModelStatus
from local_rag.models.routing import catalog_server_for_model
from local_rag.models.server_probe import model_availability_on_server

_DEFAULT_BLOCKS = (
    ("embedding_default", ModelClass.OFFLINE_EMBEDDING, "embedding"),
    ("rerank_default", ModelClass.OFFLINE_RERANKING, "rerank"),
)


def _catalog_row(repo_id: str):
    from local_rag.db.model_catalog_store import get_catalog_row_by_repo_id, is_model_catalog_enabled

    if not is_model_catalog_enabled():
        return None
    return get_catalog_row_by_repo_id(repo_id, active_only=False)


def _issue_for_block(
    block_key: str,
    block: dict,
    *,
    model_class: ModelClass,
    role: str,
) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    model_id = str(block.get("model_id") or "").strip()
    if not model_id:
        issues.append(
            CompatibilityIssue(
                code="MODEL_NOT_CONFIGURED",
                severity="block",
                message=f"{block_key} has no model_id selected.",
                remediation="Choose an active embedding and reranker from the catalog.",
            )
        )
        return issues
    source = str(block.get("source", "offline_catalog") or "offline_catalog")
    if source != "offline_catalog":
        return issues
    row = _catalog_row(model_id)
    if row is None:
        issues.append(
            CompatibilityIssue(
                code="MODEL_NOT_IN_CATALOG",
                severity="block",
                message=f"Model {model_id!r} is not registered in the catalog.",
                remediation="Ask your vendor to register and activate this model.",
            )
        )
        return issues
    if row.model_class != model_class:
        issues.append(
            CompatibilityIssue(
                code="MODEL_WRONG_CLASS",
                severity="block",
                message=f"Model {model_id!r} is not a {model_class.value} model.",
                remediation="Select a model with the correct role.",
            )
        )
        return issues
    if row.status == ModelStatus.DOWNLOADING or (row.download_pct or 0) < 100:
        issues.append(
            CompatibilityIssue(
                code="MODEL_NOT_ACTIVE",
                severity="block",
                message=f"Model {model_id!r} is still downloading ({row.download_pct or 0}%).",
                remediation="Wait for the download to finish and the model to become active.",
            )
        )
        return issues
    if row.status != ModelStatus.ACTIVE:
        issues.append(
            CompatibilityIssue(
                code="MODEL_NOT_ACTIVE",
                severity="block",
                message=f"Model {model_id!r} is not active (status={row.status.value}).",
                remediation="Activate the model in the vendor model catalog.",
            )
        )
        return issues
    if row.cloud_inference_provider:
        return issues
    server_id = catalog_server_for_model(model_id) or "bge"
    availability = model_availability_on_server(server_id, model_id, role=role)
    if availability.get("status") == "unreachable":
        issues.append(
            CompatibilityIssue(
                code="MODEL_SERVER_UNREACHABLE",
                severity="block",
                message=f"Model server for {model_id!r} is unreachable.",
                remediation="Ensure the BGE model-server container is running and healthy.",
            )
        )
        return issues
    if not availability.get("ready"):
        issues.append(
            CompatibilityIssue(
                code="MODEL_NOT_ON_SERVER",
                severity="block",
                message=f"Model {model_id!r} is not available on the model server.",
                remediation="Download weights to the BGE container or check MODELS_ROOT mounts.",
            )
        )
    return issues


def validate_platform_model_readiness(blocks: dict) -> list[CompatibilityIssue]:
    """Return compatibility issues for embedding/rerank default blocks."""
    from local_rag.db.model_catalog_store import is_model_catalog_enabled

    if not is_model_catalog_enabled():
        return []
    issues: list[CompatibilityIssue] = []
    for block_key, model_class, role in _DEFAULT_BLOCKS:
        block = blocks.get(block_key)
        if not isinstance(block, dict):
            issues.append(
                CompatibilityIssue(
                    code="MODEL_NOT_CONFIGURED",
                    severity="block",
                    message=f"Missing {block_key} block.",
                    remediation="Configure organization default models.",
                )
            )
            continue
        issues.extend(_issue_for_block(block_key, block, model_class=model_class, role=role))
    return issues
