"""Phase 1 enterprise blockers: RBAC, ACL, PII, erasure audit, usage tracking."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_rag.index.types import SearchResult
from local_rag.org.isolation import OrgIsolationError
from local_rag.security.document_acl import (
    ACCESS_MODE_OPEN,
    ACCESS_MODE_RESTRICTED,
    AclResolutionError,
    acl_fields_for_ingest,
    acl_fields_from_node,
    filter_results_by_document_acl,
    principal_may_read_chunk,
)
from local_rag.project.manifest import new_project_manifest
from local_rag.runtime_config.state import request_manifest_context
from local_rag.security.erasure_audit import log_erasure_event, rotate_erasure_audit_log
from local_rag.security.pii_scan import redact_pii_spans, scan_text_for_pii
from local_rag.security.request_principal import RequestPrincipal
from local_rag.telemetry.usage import UsageAccumulator, estimate_tokens
from local_rag.workspace.permissions import check_node_permission
from local_rag.workspace.schema import StructureNode


def test_check_node_permission_open_when_unconfigured() -> None:
    node = StructureNode(id="n1", type="collection", display_name="C")
    assert check_node_permission(node, action="read", principal=None) is True


def test_check_node_permission_denies_unlisted_reader() -> None:
    node = StructureNode(
        id="n1",
        type="collection",
        display_name="C",
        permissions={"read": ["alice"]},
    )
    assert check_node_permission(node, action="read", principal="bob") is False


def test_acl_fields_from_node_restricted() -> None:
    node = StructureNode(
        id="n1",
        type="collection",
        display_name="C",
        permissions={"read": ["alice", "bob"]},
    )
    fields = acl_fields_from_node(node)
    assert fields["access_mode"] == ACCESS_MODE_RESTRICTED
    assert "alice" in fields["access_read"]
    assert "bob" in fields["access_read"]


def test_acl_fields_for_ingest_raises_without_manifest_context() -> None:
    with pytest.raises(OrgIsolationError, match="ACL resolution requires"):
        acl_fields_for_ingest()


def test_acl_fields_for_ingest_raises_when_workspace_load_fails(monkeypatch) -> None:
    manifest = new_project_manifest("proj-a", display_name="Project A")

    def _raise_load() -> None:
        raise RuntimeError("corrupt workspace")

    monkeypatch.setattr(
        "local_rag.org.storage.resolve_project_org_context",
        lambda _project_id: ("org-a", "node-1"),
    )
    monkeypatch.setattr(
        "local_rag.workspace.loader.load_workspace",
        _raise_load,
    )
    with request_manifest_context(manifest), pytest.raises(AclResolutionError, match="Failed to resolve"):
        acl_fields_for_ingest()


def test_acl_fields_from_node_open_when_public() -> None:
    node = StructureNode(
        id="n1",
        type="collection",
        display_name="C",
        permissions={"read": ["public"]},
    )
    assert acl_fields_from_node(node)["access_mode"] == ACCESS_MODE_OPEN


def test_filter_results_by_document_acl() -> None:
    principal = RequestPrincipal(user_id="alice", email="alice@example.com")
    hits = [
        SearchResult(
            document="open doc",
            source="a.txt",
            doc_type="TXT",
            page=1,
            vector_score=0.9,
            access_mode=ACCESS_MODE_OPEN,
        ),
        SearchResult(
            document="restricted doc",
            source="b.txt",
            doc_type="TXT",
            page=1,
            vector_score=0.8,
            access_mode=ACCESS_MODE_RESTRICTED,
            access_read="bob",
        ),
    ]
    filtered = filter_results_by_document_acl(hits, principal=principal)
    assert len(filtered) == 1
    assert filtered[0].source == "a.txt"
    assert principal_may_read_chunk(
        access_mode=ACCESS_MODE_RESTRICTED,
        access_read="alice",
        principal=principal,
    )


def test_pii_scan_detects_email_and_ssn() -> None:
    report = scan_text_for_pii("Contact me at user@example.com or SSN 123-45-6789.")
    assert "email" in report.categories
    assert "ssn" in report.categories


def test_pii_redact_replaces_sensitive_values() -> None:
    redacted = redact_pii_spans("Email user@example.com")
    assert "user@example.com" not in redacted
    assert "[REDACTED_EMAIL]" in redacted


def test_usage_accumulator_totals() -> None:
    acc = UsageAccumulator()
    acc.record_embed(texts=["hello world"])
    acc.record_rerank(query="query", documents=["doc one"])
    acc.record_llm(input_text="in", output_text="out")
    assert acc.totals.embed_tokens == estimate_tokens("hello world")
    assert acc.totals.total_tokens > 0


def test_erasure_audit_chain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("local_rag.security.erasure_audit._audit_dir", lambda: tmp_path)
    log_erasure_event(org_id="org1", project_id="p1", source="file.pdf", deleted_chunks=3, actor="alice")
    audit_path = tmp_path / "erasure_audit.jsonl"
    assert audit_path.is_file()
    row = json.loads(audit_path.read_text(encoding="utf-8").strip())
    assert row["event"] == "data_erasure"
    assert row["deleted_chunks"] == 3
    assert row["entry_hash"]
    assert (tmp_path / "erasure_audit.chain").is_file()


def test_rotate_erasure_audit_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("local_rag.security.erasure_audit._audit_dir", lambda: tmp_path)
    path = tmp_path / "erasure_audit.jsonl"
    path.write_text("x" * 100, encoding="utf-8")
    assert rotate_erasure_audit_log(max_bytes=50) is True
    assert path.with_suffix(".jsonl.1").is_file()
