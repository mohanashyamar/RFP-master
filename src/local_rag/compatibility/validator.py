"""Project manifest validation — single entry point for Studio and ingest."""

from __future__ import annotations

from typing import Any

from local_rag.compatibility.catalog import get_model_spec
from local_rag.compatibility.fingerprint import build_fingerprint_from_manifest, compare_fingerprints
from local_rag.compatibility.pairing import validate_rerank_pairing
from local_rag.compatibility.probe import probe_model
from local_rag.compatibility.types import CompatibilityIssue, IndexFingerprint, UserStatus


def validate_chunking(manifest: dict[str, Any]) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    chunking = manifest.get("chunking") or {}
    prose = chunking.get("prose") or {}
    chunk_tokens = int(prose.get("chunk_tokens", 512))
    overlap_tokens = int(prose.get("overlap_tokens", 64))
    embedding = manifest.get("embedding") or {}
    model_id = str(embedding.get("model", ""))
    spec = get_model_spec(model_id) if model_id else None
    max_tokens = spec.max_input_tokens if spec else None
    if max_tokens is None and model_id:
        probe = probe_model(model_id)
        max_tokens = probe.max_input_tokens
    if max_tokens is not None and chunk_tokens > max_tokens:
        issues.append(
            CompatibilityIssue(
                code="CHUNK_TOO_LARGE",
                severity="block",
                message=f"Passage size {chunk_tokens} exceeds model limit {max_tokens}.",
                remediation="Reduce passage length or choose a different Search Stack.",
            )
        )
    if overlap_tokens >= chunk_tokens:
        issues.append(
            CompatibilityIssue(
                code="CHUNK_OVERLAP_INVALID",
                severity="block",
                message="Passage overlap must be smaller than passage size.",
                remediation="Lower overlap or increase passage size.",
            )
        )
    return issues


def validate_stack_and_rerank_changes(manifest: dict[str, Any]) -> list[CompatibilityIssue]:
    issues: list[CompatibilityIssue] = []
    fp_raw = manifest.get("index_fingerprint")
    if not fp_raw:
        return issues
    stored_stack = str(fp_raw.get("search_stack", ""))
    current_stack = str(manifest.get("search_stack", ""))
    if stored_stack and current_stack and stored_stack != current_stack:
        from local_rag.compatibility.stacks import get_search_stack
        stack = get_search_stack(current_stack)
        if stack and stored_stack in stack.requires_rebuild_on_switch_from:
            issues.append(
                CompatibilityIssue(
                    code="STACK_SWITCH",
                    severity="block",
                    message="Search quality tier changed; rebuild the knowledge base.",
                    remediation="Run ingest with clean_first: true",
                )
            )
    stored_rerank = str(fp_raw.get("reranker_model", ""))
    retrieval = manifest.get("retrieval") or {}
    rerank = retrieval.get("rerank") or {}
    current_rerank = str(rerank.get("model", ""))
    stored_embed = str(fp_raw.get("embedding_model", ""))
    current_embed = str((manifest.get("embedding") or {}).get("model", ""))
    if (
        stored_rerank
        and current_rerank
        and stored_rerank != current_rerank
        and stored_embed == current_embed
        and not any(i.code == "STACK_SWITCH" for i in issues)
    ):
        issues.append(
            CompatibilityIssue(
                code="RERANK_RESTART",
                severity="warn",
                message="Search reranking model changed.",
                remediation="Restart the API or assistant to load the new model.",
            )
        )
    return issues


def validate_generation(manifest: dict[str, Any]) -> list[CompatibilityIssue]:
    from local_rag.design.credentials import get_credential_secret
    from local_rag.formatting.profiles import KNOWN_PROFILE_IDS
    from local_rag.generation.config import generation_from_manifest, validate_generation_config

    issues: list[CompatibilityIssue] = []
    cfg = generation_from_manifest(manifest)
    for msg in validate_generation_config(cfg):
        issues.append(
            CompatibilityIssue(
                code="GENERATION_INVALID",
                severity="block",
                message=msg,
                remediation="Fix the Generator block settings and recompile.",
            )
        )
    if not cfg.enabled:
        return issues
    if cfg.credential_ref and get_credential_secret(cfg.credential_ref) is None:
        issues.append(
            CompatibilityIssue(
                code="GENERATION_CREDENTIAL_MISSING",
                severity="warn",
                message=f"Credential '{cfg.credential_ref}' was not found.",
                remediation="Add the credential on the platform canvas or clear the reference.",
            )
        )
    if cfg.context_profile not in KNOWN_PROFILE_IDS:
        issues.append(
            CompatibilityIssue(
                code="GENERATION_PROFILE_UNKNOWN",
                severity="block",
                message=f"Unknown context profile '{cfg.context_profile}'.",
                remediation="Choose default or rfp.",
            )
        )
    return issues


def validate_model_lock(manifest: dict[str, Any]) -> list[CompatibilityIssue]:
    if not manifest.get("model_locked"):
        return []
    fp_raw = manifest.get("index_fingerprint")
    if not fp_raw:
        return []
    stored_embed = str(fp_raw.get("embedding_model", ""))
    stored_chunks = int(fp_raw.get("chunk_tokens", 512))
    stored_overlap = int(fp_raw.get("overlap_tokens", 64))
    embedding = manifest.get("embedding") or {}
    current_embed = str(embedding.get("model", ""))
    prose = ((manifest.get("chunking") or {}).get("prose")) or {}
    current_chunks = int(prose.get("chunk_tokens", 512))
    current_overlap = int(prose.get("overlap_tokens", 64))
    if stored_embed != current_embed or stored_chunks != current_chunks or stored_overlap != current_overlap:
        return [
            CompatibilityIssue(
                code="MODEL_LOCKED",
                severity="block",
                message="Embedding model and chunking are locked after first ingest. Create a new collection to use a different model.",
                remediation="Create a new collection configured with the desired model, then ingest your documents there.",
            )
        ]
    return []


def validate_legacy_excel_mode(manifest: dict[str, Any]) -> list[CompatibilityIssue]:
    chunking = manifest.get("chunking") or {}
    tabular = chunking.get("tabular") or {}
    mode = str(tabular.get("mode") or "tabular").strip().lower()
    if mode in {"pandas_gfm", "markitdown"}:
        return [
            CompatibilityIssue(
                code="LEGACY_EXCEL_MODE",
                severity="warn",
                message=f"Excel ingest mode {mode!r} loses row-level tabular chunks.",
                remediation="Set chunking.tabular.mode to tabular and re-ingest.",
            )
        ]
    return []


def validate_project(manifest: dict[str, Any]) -> list[CompatibilityIssue]:
    """Return all compatibility issues for a manifest (no side effects)."""
    issues: list[CompatibilityIssue] = []
    issues.extend(validate_chunking(manifest))
    issues.extend(validate_legacy_excel_mode(manifest))
    issues.extend(validate_generation(manifest))
    issues.extend(validate_model_lock(manifest))
    embedding = manifest.get("embedding") or {}
    retrieval = manifest.get("retrieval") or {}
    rerank = retrieval.get("rerank") or {}
    embed_model = str(embedding.get("model", ""))
    rerank_model = str(rerank.get("model", ""))
    if embed_model and rerank_model:
        issues.extend(validate_rerank_pairing(embed_model, rerank_model))
    stored_fp = IndexFingerprint.from_dict(manifest.get("index_fingerprint"))
    current_fp = build_fingerprint_from_manifest(manifest)
    if current_fp is not None:
        issues.extend(compare_fingerprints(stored_fp, current_fp))
    issues.extend(validate_stack_and_rerank_changes(manifest))
    return issues


def resolve_user_status(issues: list[CompatibilityIssue]) -> UserStatus:
    """Map internal issues to consumer-facing status."""
    blocking = [i for i in issues if i.severity == "block"]
    if not blocking:
        rerank_only = all(i.code in ("RERANK_RESTART", "RERANK_INCOMPATIBLE") for i in issues)
        if issues and rerank_only:
            return "restart_required"
        return "ready"
    codes = {i.code for i in blocking}
    if codes <= {"RERANK_RESTART"}:
        return "restart_required"
    return "rebuild_required"
