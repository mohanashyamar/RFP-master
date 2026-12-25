"""Unmocked integration tests for layout-aware PDF extraction, bounding boxes, and preview API."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.models import ChunkResult
from api.services.openai_compat import format_citations
from local_rag.index.bm25_store import (
    load_bm25_payload,
    rebuild_bm25_from_collection,
    search_bm25_payload,
)
from local_rag.ingest.chunk_meta import chunk_item_to_index_meta
from local_rag.ingest.chunking import file_hash, process_file_chunks
from local_rag.ingest.pdf_layout import extract_pdf_layout, render_pdf_page_png
from local_rag.project.context import project_uploads_dir
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.loader import clear_workspace_cache, save_workspace
from local_rag.workspace.schema import (
    NODE_COLLECTION,
    NODE_DIVISION,
    NODE_ORGANIZATION,
    NODE_TEAM,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
)


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_multi_element_pdf(path: Path) -> Path:
    """Create a valid 2-page PDF with headings, paragraphs, list items, and a ruled table."""
    # Page 1: Heading (18pt bold), paragraph (11pt), and a 3x3 ruled table.
    p1_ops: list[str] = [
        "BT /F2 18 Tf 72 730 Td (" + _pdf_escape("Quarterly Security Architecture Report") + ") Tj ET",
        "BT /F1 11 Tf 72 690 Td ("
        + _pdf_escape("Zero-trust encryption protects all tenant knowledge bases and vector indexes.")
        + ") Tj ET",
        "BT /F1 11 Tf 72 674 Td ("
        + _pdf_escape("All audit trails are signed and verified during nightly compliance reviews.")
        + ") Tj ET",
        # Ruled table: x in [72, 222, 372, 522], y in [580, 550, 520, 490]
        "0.5 w",
        "72 580 m 522 580 l S",
        "72 550 m 522 550 l S",
        "72 520 m 522 520 l S",
        "72 490 m 522 490 l S",
        "72 580 m 72 490 l S",
        "222 580 m 222 490 l S",
        "372 580 m 372 490 l S",
        "522 580 m 522 490 l S",
        "BT /F2 10 Tf 80 562 Td (Control) Tj ET",
        "BT /F2 10 Tf 230 562 Td (Status) Tj ET",
        "BT /F2 10 Tf 380 562 Td (Coverage) Tj ET",
        "BT /F1 10 Tf 80 532 Td (TLS_1_3) Tj ET",
        "BT /F1 10 Tf 230 532 Td (Enabled) Tj ET",
        "BT /F1 10 Tf 380 532 Td (100pct) Tj ET",
        "BT /F1 10 Tf 80 502 Td (Postgres_RLS) Tj ET",
        "BT /F1 10 Tf 230 502 Td (Enforced) Tj ET",
        "BT /F1 10 Tf 380 502 Td (AllOrgs) Tj ET",
    ]
    p2_ops: list[str] = [
        "BT /F2 18 Tf 72 730 Td (" + _pdf_escape("Disaster Recovery Checklist") + ") Tj ET",
        "BT /F1 11 Tf 72 690 Td (" + _pdf_escape("- Verify SHA-256 backup manifests daily") + ") Tj ET",
        "BT /F1 11 Tf 72 672 Td (" + _pdf_escape("- Test dry-run restore procedures every sprint") + ") Tj ET",
        "BT /F1 11 Tf 72 630 Td ("
        + _pdf_escape("Recovery point objective remains under fifteen minutes across all regions.")
        + ") Tj ET",
    ]

    stream1 = "\n".join(p1_ops).encode("latin-1")
    stream2 = "\n".join(p2_ops).encode("latin-1")

    objects: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 7 0 R >>\nendobj\n"
        ),
        (
            b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 8 0 R >>\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
        f"7 0 obj\n<< /Length {len(stream1)} >>\nstream\n".encode("latin-1") + stream1 + b"\nendstream\nendobj\n",
        f"8 0 obj\n<< /Length {len(stream2)} >>\nstream\n".encode("latin-1") + stream2 + b"\nendstream\nendobj\n",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    path.write_bytes(bytes(out))
    return path


class _InMemoryCollectionAdapter:
    def __init__(self, ids: list[str], documents: list[str], metadatas: list[dict[str, Any]]) -> None:
        self._ids = ids
        self._documents = documents
        self._metadatas = metadatas

    def count(self) -> int:
        return len(self._ids)

    def get(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        include: list[str] | None = None,
        **_: Any,
    ) -> dict[str, Any]:
        end = len(self._ids) if limit is None else offset + limit
        return {
            "ids": self._ids[offset:end],
            "documents": self._documents[offset:end],
            "metadatas": self._metadatas[offset:end],
        }


@pytest.fixture
def isolated_preview_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Any]]:
    monkeypatch.setenv("PROJECT_STORE", "file")
    monkeypatch.setenv("LOCAL_RAG_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")

    from local_rag.project import context as proj_ctx
    from local_rag.project import loader as proj_loader
    from local_rag.runtime_config import paths as rc_paths

    projects_dir = tmp_path / "projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(rc_paths, "active_project_root", lambda: tmp_path)
    monkeypatch.setattr(proj_loader, "projects_root", lambda: projects_dir)
    monkeypatch.setattr(proj_ctx, "projects_root", lambda: projects_dir)
    workspace_dir = projects_dir / "_workspace"
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: workspace_dir)
    clear_workspace_cache()

    org_a, org_b = "org-pdf-alpha", "org-pdf-beta"
    proj_a, proj_b = "pdf-alpha-kb", "pdf-beta-kb"

    ws = WorkspaceManifest(
        organizations=[
            OrganizationRecord(id=org_a, display_name="PDF Alpha"),
            OrganizationRecord(id=org_b, display_name="PDF Beta"),
        ],
        nodes=[
            StructureNode(id="node-org-a", display_name="PDF Alpha", type=NODE_ORGANIZATION, org_id=org_a),
            StructureNode(id="node-div-a", display_name="Div A", type=NODE_DIVISION, parent_id="node-org-a", org_id=org_a),
            StructureNode(id="node-team-a", display_name="Team A", type=NODE_TEAM, parent_id="node-div-a", org_id=org_a),
            StructureNode(id="node-col-a", display_name="Alpha PDF KB", type=NODE_COLLECTION, parent_id="node-team-a", org_id=org_a, project_id=proj_a),
            StructureNode(id="node-org-b", display_name="PDF Beta", type=NODE_ORGANIZATION, org_id=org_b),
            StructureNode(id="node-div-b", display_name="Div B", type=NODE_DIVISION, parent_id="node-org-b", org_id=org_b),
            StructureNode(id="node-team-b", display_name="Team B", type=NODE_TEAM, parent_id="node-div-b", org_id=org_b),
            StructureNode(id="node-col-b", display_name="Beta PDF KB", type=NODE_COLLECTION, parent_id="node-team-b", org_id=org_b, project_id=proj_b),
        ],
    )
    save_workspace(ws)
    save_manifest(new_project_manifest(proj_a, display_name="Alpha PDF KB"))
    save_manifest(new_project_manifest(proj_b, display_name="Beta PDF KB"))

    uploads_a = project_uploads_dir(proj_a)
    uploads_a.mkdir(parents=True, exist_ok=True)
    pdf_path = _build_multi_element_pdf(uploads_a / "security_report.pdf")
    (uploads_a / "notes.md").write_text("# Release Notes\n\nAll systems nominal.\n", encoding="utf-8")

    # Also create an outside file + symlink inside uploads_a to verify symlink escape rejection.
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("TOP_SECRET_OUTSIDE_FILE", encoding="utf-8")
    symlink_escape = uploads_a / "escape_link.txt"
    symlink_escape.symlink_to(outside_secret)

    key_a = "sk-pdf-alpha-key-1001"
    key_b = "sk-pdf-beta-key-2002"
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps({key_a: [org_a], key_b: [org_b]}))

    try:
        yield {"org_a": org_a, "org_b": org_b, "proj_a": proj_a, "proj_b": proj_b, "key_a": key_a, "key_b": key_b, "pdf_path": pdf_path}
    finally:
        clear_workspace_cache()


def test_pdf_layout_extracts_headings_tables_and_normalized_bboxes(tmp_path: Path) -> None:
    pdf_path = _build_multi_element_pdf(tmp_path / "architecture.pdf")
    doc = extract_pdf_layout(pdf_path)

    assert doc.backend == "pdfplumber"
    assert doc.page_count == 2
    assert len(doc.pages) == 2

    page1 = doc.pages[0]
    assert page1.page == 1
    assert page1.width == pytest.approx(612.0, abs=1.0)
    assert page1.height == pytest.approx(792.0, abs=1.0)

    block_types = {b.block_type for b in page1.blocks}
    assert "heading" in block_types
    assert "table" in block_types

    table_blocks = [b for b in page1.blocks if b.block_type == "table"]
    assert len(table_blocks) >= 1
    assert "| Control | Status | Coverage |" in table_blocks[0].markdown
    assert "TLS_1_3" in table_blocks[0].markdown
    assert "Postgres_RLS" in table_blocks[0].markdown

    all_bboxes = [bbox for page in doc.pages for blk in page.blocks for bbox in blk.bboxes]
    assert len(all_bboxes) >= 4
    for bbox in all_bboxes:
        assert 1 <= bbox.page <= 2
        assert 0.0 <= bbox.x0 < bbox.x1 <= 1.0
        assert 0.0 <= bbox.y0 < bbox.y1 <= 1.0

    png_bytes = render_pdf_page_png(pdf_path, 1)
    assert png_bytes is not None
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")


def test_pdf_chunks_preserve_bboxes_through_bm25_and_citation_serialization(
    tmp_path: Path,
    isolated_preview_env: dict[str, Any],
) -> None:
    pdf_path: Path = isolated_preview_env["pdf_path"]
    org_a: str = isolated_preview_env["org_a"]
    proj_a: str = isolated_preview_env["proj_a"]

    chunks = process_file_chunks(str(pdf_path))
    assert len(chunks) >= 2
    assert any(isinstance(ch.get("bboxes"), list) and len(ch["bboxes"]) > 0 for ch in chunks)

    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.project.context import get_active_project_id, set_active_project_id

    doc_hash = file_hash(pdf_path)
    ids: list[str] = []
    docs: list[str] = []
    metas: list[dict[str, Any]] = []
    prior_project = get_active_project_id()
    org_token = set_active_org_id(org_a)
    try:
        set_active_project_id(proj_a)
        for idx, ch in enumerate(chunks):
            ids.append(f"pdf-chunk-{idx}")
            docs.append(ch["embed_text"])
            meta = chunk_item_to_index_meta(
                ch,
                source=pdf_path.name,
                file_type="pdf",
                doc_hash=doc_hash,
                ingested_at="2026-12-25T10:00:00Z",
                chunk_index=idx,
                scope_fields={"org_id": org_a, "project_id": proj_a},
            )
            metas.append(meta)
    finally:
        set_active_project_id(prior_project)
        reset_active_org_id(org_token)

    bm25_dir = tmp_path / "bm25_db"
    bm25_dir.mkdir(parents=True, exist_ok=True)
    adapter = _InMemoryCollectionAdapter(ids, docs, metas)
    rebuild_bm25_from_collection(adapter, db_path=bm25_dir)
    payload = load_bm25_payload(bm25_dir)
    assert payload is not None

    hits = search_bm25_payload(
        payload,
        "Zero-trust encryption tenant knowledge bases",
        n_results=5,
        where={"org_id": {"$eq": org_a}},
    )
    assert len(hits) >= 1
    top = hits[0]
    assert top.page == 1
    assert isinstance(top.bboxes, list) and len(top.bboxes) >= 1
    first_box = top.bboxes[0]
    assert first_box["page"] == 1
    assert 0.0 <= first_box["x0"] < first_box["x1"] <= 1.0
    assert 0.0 <= first_box["y0"] < first_box["y1"] <= 1.0

    chunk_result = ChunkResult.from_search_result(top).model_dump()
    assert chunk_result["page"] == 1
    assert chunk_result["bboxes"] == top.bboxes

    openai_citations = format_citations([chunk_result])
    assert len(openai_citations) == 1
    assert openai_citations[0].page == 1
    assert openai_citations[0].bboxes == top.bboxes


def test_preview_endpoint_enforces_auth_cross_org_path_traversal_and_serves_previews(
    real_api_client: TestClient,
    isolated_preview_env: dict[str, Any],
) -> None:
    org_a = isolated_preview_env["org_a"]
    proj_a = isolated_preview_env["proj_a"]
    key_a = isolated_preview_env["key_a"]
    key_b = isolated_preview_env["key_b"]

    # 1. Unauthenticated caller -> 401
    unauth = real_api_client.get(f"/api/projects/{proj_a}/documents/security_report.pdf/preview")
    assert unauth.status_code == 401

    # 2. Cross-org caller -> 403/404
    cross_org = real_api_client.get(
        f"/api/projects/{proj_a}/documents/security_report.pdf/preview",
        headers={"X-API-Key": key_b, "X-Org-Id": org_a},
    )
    assert cross_org.status_code in {403, 404}

    auth_headers = {"X-API-Key": key_a, "X-Org-Id": org_a}

    # 3. Path traversal & symlink escape rejected
    for bad_path in (
        "../../etc/passwd",
        "..%2F..%2Fetc%2Fpasswd",
        "escape_link.txt",
    ):
        resp = real_api_client.get(
            f"/api/projects/{proj_a}/documents/{bad_path}/preview",
            headers=auth_headers,
        )
        assert resp.status_code in {400, 403, 404}, f"Expected rejection for {bad_path}, got {resp.status_code}"
        assert "TOP_SECRET_OUTSIDE_FILE" not in resp.text

    # 4. Authorized JSON preview returns page dimensions, blocks, and normalized bboxes
    json_resp = real_api_client.get(
        f"/api/projects/{proj_a}/documents/security_report.pdf/preview?page=1&format=json",
        headers=auth_headers,
    )
    assert json_resp.status_code == 200
    body = json_resp.json()
    assert body["doc_type"] == "pdf"
    assert body["page"] == 1
    assert body["page_count"] == 2
    assert len(body["blocks"]) >= 2
    assert any(len(b["bboxes"]) > 0 for b in body["blocks"])

    # 5. Authorized PDF stream carries nosniff + inline disposition
    pdf_resp = real_api_client.get(
        f"/api/projects/{proj_a}/documents/security_report.pdf/preview?page=1&format=pdf",
        headers=auth_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.headers.get("x-content-type-options") == "nosniff"
    assert "inline" in (pdf_resp.headers.get("content-disposition") or "")
    assert pdf_resp.content.startswith(b"%PDF-1.4")

    # 6. Authorized PNG preview renders page 1
    png_resp = real_api_client.get(
        f"/api/projects/{proj_a}/documents/security_report.pdf/preview?page=1&format=png",
        headers=auth_headers,
    )
    assert png_resp.status_code == 200
    assert png_resp.headers["content-type"].startswith("image/png")
    assert png_resp.headers.get("x-content-type-options") == "nosniff"
    assert png_resp.content.startswith(b"\x89PNG\r\n\x1a\n")

    # 7. Authorized non-PDF text preview fallback
    md_resp = real_api_client.get(
        f"/api/projects/{proj_a}/documents/notes.md/preview?page=1&format=json",
        headers=auth_headers,
    )
    assert md_resp.status_code == 200
    md_body = md_resp.json()
    assert md_body["doc_type"] == "md"
    assert md_body["has_image_preview"] is False
    assert "All systems nominal" in md_body["text"]
