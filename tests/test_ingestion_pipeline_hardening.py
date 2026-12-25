"""Regression tests for ingestion pipeline hardening (23 bugs, cross-layer alignment, and production gaps)."""

from __future__ import annotations

import hashlib
import os
import time
import zipfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pandas as pd
import pytest
from fastapi import HTTPException, UploadFile


# ── P0 #1: Scoped org .env in ingest-worker ───────────────────────────────────

def test_p0_1_scoped_org_dotenv_restores_environ(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.runtime.bootstrap import scoped_org_dotenv

    env_a = tmp_path / "org_a.env"
    env_a.write_text("COHERE_API_KEY=org-a-secret\nORG_A_ONLY=1\n", encoding="utf-8")
    env_b = tmp_path / "org_b.env"
    env_b.write_text("COHERE_API_KEY=org-b-secret\n", encoding="utf-8")
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    monkeypatch.delenv("ORG_A_ONLY", raising=False)
    monkeypatch.setattr(
        "local_rag.org.env_secrets.org_env_path",
        lambda oid: env_a if oid == "org-a" else env_b,
    )

    with scoped_org_dotenv("org-a"):
        assert os.environ.get("COHERE_API_KEY") == "org-a-secret"
        assert os.environ.get("ORG_A_ONLY") == "1"
    assert "COHERE_API_KEY" not in os.environ
    assert "ORG_A_ONLY" not in os.environ

    with scoped_org_dotenv("org-b"):
        assert os.environ.get("COHERE_API_KEY") == "org-b-secret"
        assert "ORG_A_ONLY" not in os.environ
    assert "COHERE_API_KEY" not in os.environ


# ── P0 #2: Per-job IngestCancelToken reset ────────────────────────────────────

def test_p0_2_cancel_token_reset_prevents_poisoning() -> None:
    from api.ingest_jobs import IngestJobStore

    store = IngestJobStore()
    tok1 = store.cancel_token_for("proj-x")
    tok1.request_cancel()
    assert tok1.is_cancelled()
    store.reset_cancel_token("proj-x")
    tok2 = store.cancel_token_for("proj-x")
    assert tok2 is not tok1
    assert not tok2.is_cancelled()
    assert not tok2.is_paused()


# ── P0 #3 & P2 #18: Streaming rollback, quota delta & chunk_index offset ──────

def test_p0_3_streaming_ingest_rolls_back_on_mid_file_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.ingest.incremental_stream import apply_incremental_ingest_streaming

    doc_path = tmp_path / "doc.txt"
    doc_path.write_text("hello", encoding="utf-8")
    added_calls: list[list[str]] = []
    deleted_ids: list[str] = []

    class FakeCollection:
        def get(self, **_kw):
            return {"ids": ["old-1"], "metadatas": [{"source": "doc.txt", "content_hash": "oldh", "chunk_index": 5}]}

        def delete(self, ids):
            deleted_ids.extend(ids)

    def fake_batch_add(_coll, _emb, ids, _texts, _metas):
        added_calls.append(list(ids))
        if len(added_calls) == 2:
            raise RuntimeError("embedding server 500")

    def chunk_iter():
        for i in range(60):
            yield {"embed_text": f"chunk text number {i} " * 5, "content_hash": f"h{i}", "page": 1, "total": 1}

    monkeypatch.setattr("local_rag.security.document_acl.acl_fields_for_ingest", lambda: {})
    monkeypatch.setattr(
        "local_rag.ingest.incremental_stream._resolve_dense_store",
        lambda _c, _e: None,
    )
    with pytest.raises(RuntimeError, match="embedding server 500"):
        apply_incremental_ingest_streaming(
            FakeCollection(),
            None,
            doc_path,
            chunk_iter(),
            doc_hash="dh1",
            ingested_at="2026-12-25T00:00:00Z",
            batch_add=fake_batch_add,
            scope_fields={"org_id": "org-a", "project_id": "proj-1"},
            window_size=50,
        )
    # Window 1 added 50 IDs; window 2 failed -> window 1 IDs must be rolled back
    assert len(added_calls[0]) == 50
    assert set(added_calls[0]).issubset(set(deleted_ids))


def test_p2_18_streaming_ingest_offsets_chunk_index_and_credits_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from local_rag.ingest.incremental_stream import apply_incremental_ingest_streaming

    doc_path = tmp_path / "doc.txt"
    doc_path.write_text("hello", encoding="utf-8")
    captured_metas: list[dict] = []
    captured_quota_deltas: list[int] = []

    class FakeCollection:
        def get(self, **_kw):
            return {
                "ids": ["old-1", "old-2"],
                "metadatas": [
                    {"source": "doc.txt", "content_hash": "keep-h", "chunk_index": 7},
                    {"source": "doc.txt", "content_hash": "drop-h", "chunk_index": 8},
                ],
            }

        def delete(self, ids):
            pass

    def fake_commit(_coll, _emb, **kw):
        if kw.get("metas"):
            captured_metas.extend(kw["metas"])
            captured_quota_deltas.append(kw.get("quota_additional_chunks"))

    monkeypatch.setattr(
        "local_rag.ingest.incremental_stream._resolve_dense_store",
        lambda _c, _e: None,
    )
    monkeypatch.setattr("local_rag.security.document_acl.acl_fields_for_ingest", lambda: {})
    monkeypatch.setattr(
        "local_rag.ingest.incremental_stream.commit_incremental_writes",
        fake_commit,
    )

    chunks = [
        {"embed_text": "unchanged chunk body text here", "content_hash": "keep-h", "page": 1, "total": 1},
        {"embed_text": "replaced chunk body text here", "content_hash": "new-h1", "page": 1, "total": 1},
        {"embed_text": "brand new chunk body text here", "content_hash": "new-h2", "page": 1, "total": 1},
    ]
    added, deleted, unchanged, _nids, _rids, _errs = apply_incremental_ingest_streaming(
        FakeCollection(),
        None,
        doc_path,
        iter(chunks),
        doc_hash="dh2",
        ingested_at="2026-12-25T00:00:00Z",
        batch_add=lambda *_a, **_k: None,
        scope_fields={"org_id": "org-a", "project_id": "proj-1"},
    )
    assert added == 2
    assert deleted == 1
    assert unchanged == 1
    # Max existing chunk_index was 8 -> new chunks start at 9, 10
    assert [m["chunk_index"] for m in captured_metas] == [9, 10]
    # 1 unchanged, 1 replaced (reclaim credit = 1), 1 net new -> quota delta = 1
    assert captured_quota_deltas == [1]


# ── P0 #4 & P1 #5: /ingest/resume forces clean_first=False & clears pause first

def test_p0_4_and_p1_5_resume_forces_clean_first_false_and_clears_pause_before_dispatch() -> None:
    from api.deps.org_scope import ProjectOrgScope
    from api.routes.project_ingest import resume_project_ingest

    call_order: list[str] = []
    captured_req = {}

    def fake_clear_pause(pid: str, *, org_id: str | None = None) -> None:
        call_order.append(f"clear_pause:{pid}:{org_id}")

    def fake_dispatch(req):
        call_order.append("dispatch")
        captured_req["clean_first"] = req.clean_first
        captured_req["thread_clean_first"] = req.thread_args[0]
        return {"status": "queued", "job_id": "job-resumed"}

    checkpoint = {
        "project_id": "proj-1",
        "org_id": "org-a",
        "remaining_paths": ["/tmp/b.pdf"],
        "payload": {"clean_first": True, "formats": None, "sweep_removed_sources": False},
    }
    with (
        patch("api.routes.project_ingest.require_ingest_mutation_gates", return_value="org-a"),
        patch("api.routes.project_ingest.load_manifest", return_value=SimpleNamespace()),
        patch("api.routes.project_ingest.require_embedding_ready_for_ingest"),
        patch("api.jobs.ingest_checkpoints.load_ingest_checkpoint", return_value=checkpoint),
        patch("api.jobs.ingest_checkpoints.clear_ingest_pause", side_effect=fake_clear_pause),
        patch("api.jobs.ingest_checkpoints.clear_ingest_checkpoint"),
        patch("api.services.ingest_start.dispatch_project_ingest_start", side_effect=fake_dispatch),
    ):
        res = resume_project_ingest(project_id="proj-1", scope=ProjectOrgScope(project_id="proj-1", org_id="org-a"), job_id="job-1")

    assert res["job_id"] == "job-resumed"
    assert captured_req["clean_first"] is False
    assert captured_req["thread_clean_first"] is False
    assert call_order == ["clear_pause:proj-1:org-a", "dispatch"]


# ── P1 #6 & #7: Pre-run cancel clears Redis flag + 90s heartbeat reconciliation

def test_p1_6_pre_run_cancel_clears_redis_cancel_flag() -> None:
    from api.workers import ingest_worker

    record = SimpleNamespace(namespace="proj-1", org_id="org-a", status="queued", finished_at=None)
    repo = MagicMock()
    with (
        patch.object(ingest_worker, "is_ingest_cancel_requested", return_value=True),
        patch.object(ingest_worker, "finalize_ingest_reservation") as fin,
        patch.object(ingest_worker, "clear_ingest_cancel_requested") as clr,
    ):
        assert ingest_worker._cancel_job_before_run(record, repo, "job-1") is True
    assert record.status == "cancelled"
    fin.assert_called_once_with("proj-1", org_id="org-a")
    clr.assert_called_once_with("proj-1", org_id="org-a")


def test_p1_7_reconcile_stale_running_jobs_uses_90s_heartbeat_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.jobs import ingest_queue_lifecycle as lq

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("INGEST_JOB_TIMEOUT_SECONDS", "7200")
    fake_now = 1_000_000.0
    entry_120s_old = {
        "job_id": "job-stale",
        "status": "running",
        "started_at": fake_now - 120.0,
        "org_id": "org-a",
    }
    fake_client = MagicMock()
    fake_client.scan_iter.return_value = ["ingest:job:job-stale"]
    fake_client.get.return_value = __import__('json').dumps(entry_120s_old)
    reconciled_ids: list[str] = []
    with (
        patch.object(lq, "_redis_client", return_value=fake_client),
        patch.object(lq.time, "time", return_value=fake_now),
        patch.object(lq, "_reconcile_stale_job_record", side_effect=lambda jid, _age, _now: reconciled_ids.append(jid) or True),
    ):
        count = lq.reconcile_stale_running_jobs()
    assert count == 1
    assert reconciled_ids == ["job-stale"]


# ── P1 #12: Embedding HTTP 429 retry + response length validation ─────────────

def test_p1_12_http_embedding_retries_429_and_validates_count(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider

    monkeypatch.setenv("EMBEDDING_SERVER_URL", "http://bge:8080")
    calls = []

    class FakeResp:
        def __init__(self, status_code: int, body, headers=None):
            self.status_code = status_code
            self._body = body
            self.headers = headers or {}

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=MagicMock(), response=self)

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, **_kw):
            pass

        def post(self, url, **_kw):
            calls.append(url)
            if len(calls) == 1:
                return FakeResp(429, {"error": "rate"}, headers={"Retry-After": "0.01"})
            return FakeResp(200, {"embeddings": [[0.1, 0.2], [0.3, 0.4]]})

        def close(self):
            pass

    monkeypatch.setattr("local_rag.providers.embedding.http_inference.httpx.Client", FakeClient)
    monkeypatch.setattr("local_rag.providers.embedding.http_retry.time.sleep", lambda _s: None)
    prov = HttpEmbeddingProvider("BAAI/bge-m3")
    vecs = prov.embed_documents(["a", "b"])
    assert len(calls) == 2
    assert vecs == [[0.1, 0.2], [0.3, 0.4]]

    # Mismatched count must raise RuntimeError
    with pytest.raises(RuntimeError, match="count mismatch"):
        prov.embed_documents(["only-one"])
    prov.close()


# ── P1 #9 & #10: Connector short-doc fallback + post-index DB commit ──────────

def test_p1_9_connector_short_doc_fallback_has_page_total_and_safety(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.connectors.base import ConnectorDocument
    from local_rag.connectors.sync_engine import _chunk_and_build_rows

    md = tmp_path / "short.md"
    md.write_text("Hi there", encoding="utf-8")
    monkeypatch.setattr("local_rag.security.document_acl.acl_fields_for_ingest", lambda: {})
    monkeypatch.setattr("local_rag.connectors.sync_engine.process_file_chunks", lambda _p: [])
    doc = ConnectorDocument(
        external_id="ext-1",
        title="Short",
        content="Hi there",
        source_url="https://example.com/1",
        content_hash="abc",
    )
    rows = _chunk_and_build_rows(
        org_id="org-a",
        project_id="proj-1",
        connector_id="conn-1",
        doc=doc,
        doc_name="short.md",
        file_path=md,
        now_iso="2026-12-25T00:00:00Z",
    )
    assert len(rows) == 1
    assert rows[0][2]["page"] == 1
    assert rows[0][2]["total"] == 1


# ── P1 #13: Excel direct openpyxl load & .xls off-by-one ──────────────────────

def test_p1_13_xlsx_direct_load_without_bytesio_and_xls_row_offset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from openpyxl import Workbook
    from local_rag.ingest.tabular.loaders import _apply_xls_merged_cells, read_xlsx_frames_flatten_merges

    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["Category", "Item"])
    ws.append(["Security", "MFA"])
    ws.append(["", "SSO"])
    ws.merge_cells("A2:A3")
    xlsx_path = tmp_path / "merged.xlsx"
    wb.save(xlsx_path)
    wb.close()

    frames, _meta = read_xlsx_frames_flatten_merges(str(xlsx_path))
    df = frames["Sheet1"]
    assert list(df["Category"]) == ["Security", "Security"]
    assert list(df["Item"]) == ["MFA", "SSO"]

    # Verify .xls merged-cell row offset subtracts 1 for header row
    class FakeSheet:
        merged_cells = [(1, 3, 0, 1)]  # Excel rows 1..2 (0-indexed) -> data rows 0..1
        def cell_value(self, r, c):
            return "GroupA"

    class FakeBook:
        def sheet_by_name(self, _n):
            return FakeSheet()

    monkeypatch.setitem(__import__("sys").modules, "xlrd", SimpleNamespace(open_workbook=lambda *_a, **_k: FakeBook()))
    xls_df = pd.DataFrame({"Cat": ["GroupA", "", "Other"], "Val": ["1", "2", "3"]})
    out = _apply_xls_merged_cells("fake.xls", "Sheet1", xls_df)
    assert list(out["Cat"]) == ["GroupA", "GroupA", "Other"]


# ── P2 #16 & #17: Tabular rerank_text PII redaction & short-row drop count ────

def test_p2_16_and_17_tabular_rerank_pii_redaction_and_short_row_not_quarantined(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    from local_rag.ingest.chunking import _append_tabular_or_quarantine
    from local_rag.ingest.chunking_helpers import append_tabular_chunk

    monkeypatch.setenv("PII_INGEST_REDACT", "true")
    out: list[dict] = []
    append_tabular_chunk(
        out,
        raw_text="Customer record summary for row 1 with enough text to pass threshold.",
        section_meta={
            "chunk_kind": "row",
            "rerank_text": "Contact jane.doe@example.com for invoice 12345.",
        },
        ingest_source="test",
        source_label="data.csv",
        tabular_min_chars=10,
    )
    assert len(out) == 1
    assert "jane.doe@example.com" not in out[0]["rerank_text"]

    # Short tabular row must be counted as dropped, NOT security-quarantined
    out2: list[dict] = []
    dropped = [0]
    q = _append_tabular_or_quarantine(
        out2,
        raw_text="tiny",
        section_meta={"chunk_kind": "row"},
        ingest_source="test",
        source_label="data.csv",
        dropped=dropped,
        quarantine_suspicious=True,
        tabular_min_chars=50,
        content_hash_excludes_source_prefix=False,
    )
    assert q == 0
    assert dropped[0] == 1


# ── P2 #19, #20 & Gaps #1, #4: Upload validation, TOCTOU, glob escape, XML ────

def test_p2_19_dot_in_stem_allowed_but_executable_double_ext_rejected() -> None:
    from api.services.upload_validation import reject_double_extension_filename

    assert reject_double_extension_filename("v2.1_report.pdf") is None
    assert reject_double_extension_filename("Q1.2026.xlsx") is None
    assert reject_double_extension_filename("invoice.exe.pdf") is not None
    assert reject_double_extension_filename("script.ps1.txt") is not None


def test_gap_4_null_byte_binary_disguised_as_txt_rejected(tmp_path: Path) -> None:
    from api.services.upload_validation import text_binary_payload_reason

    bad = tmp_path / "fake.txt"
    bad.write_bytes(b"ELF\x00\x01\x02binary")
    assert text_binary_payload_reason(bad, extension=".txt") is not None
    good = tmp_path / "real.txt"
    good.write_text("plain utf-8 text", encoding="utf-8")
    assert text_binary_payload_reason(good, extension=".txt") is None


def test_p2_20_atomic_unique_dest_and_glob_escaped_find(tmp_path: Path) -> None:
    from api.services.ingest_file_delete import _find_staged_file
    from api.services.upload import resolve_unique_dest

    d1 = resolve_unique_dest(tmp_path, "report.pdf")
    d2 = resolve_unique_dest(tmp_path, "report.pdf")
    assert d1.name == "report.pdf"
    assert d2.name == "report_1.pdf"
    assert d1 != d2

    nested = tmp_path / "sub"
    nested.mkdir()
    bracketed = nested / "[draft].pdf"
    bracketed.write_bytes(b"%PDF-1.4")
    assert _find_staged_file(tmp_path, "[draft].pdf") == bracketed


def test_gap_1_web_crawler_sitemap_blocks_xml_bomb() -> None:
    from local_rag.connectors.web_crawler import _parse_sitemap_urls

    bomb = """<?xml version="1.0"?>
    <!DOCTYPE lolz [
      <!ENTITY lol "lol">
      <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
    ]>
    <urlset><url><loc>&lol2;</loc></url></urlset>"""
    assert _parse_sitemap_urls(bomb) == []


def test_cross_layer_4_collect_staged_paths_excludes_connectors_dir(tmp_path: Path) -> None:
    from api.services.ingest_start import collect_staged_paths

    (tmp_path / "user.pdf").write_bytes(b"%PDF-1.4")
    conn_dir = tmp_path / "connectors" / "c1"
    conn_dir.mkdir(parents=True)
    (conn_dir / "synced.md").write_text("# synced", encoding="utf-8")
    staged = collect_staged_paths(tmp_path, {".pdf", ".md"})
    assert [Path(p).name for p in staged] == ["user.pdf"]


def test_p2_23_streaming_file_hash_matches_sha256(tmp_path: Path) -> None:
    from local_rag.ingest.chunking import file_hash

    f = tmp_path / "big.bin"
    payload = b"nexus-rag-ingest" * 1000
    f.write_bytes(payload)
    assert file_hash(f) == hashlib.sha256(payload).hexdigest()


def test_gap_3_non_ascii_chars_per_token_budget() -> None:
    from local_rag.ingest.chunking_helpers import _effective_chars_per_token

    assert _effective_chars_per_token("Hello world standard English prose.") == 4
    assert _effective_chars_per_token("வணக்கம் உலகம் தமிழ் உரை சோதனை") == 2
