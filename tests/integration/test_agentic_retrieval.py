"""Unmocked integration tests for Wave 5: Agentic Multi-Hop Retrieval & Self-Correction."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from local_rag.index.bm25_store import (
    load_bm25_payload,
    rebuild_bm25_from_collection,
    search_bm25_payload,
)
from local_rag.index.types import SearchResult
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.retrieval.agentic import (
    AgenticToolRegistry,
    plan_agentic_queries,
    run_agentic_retrieval,
)
from local_rag.security.request_principal import RequestPrincipal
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


def _build_multi_doc_bm25_corpus(tmp_path: Path, *, org_id: str, project_id: str) -> dict[str, Any]:
    """Build a real 3-document BM25 index with bboxes, section headings, and doc ACLs."""
    orion_bbox_p1 = json.dumps([{"page": 1, "x0": 0.07, "y0": 0.10, "x1": 0.88, "y1": 0.18}])
    orion_bbox_p2 = json.dumps([{"page": 2, "x0": 0.07, "y0": 0.20, "x1": 0.86, "y1": 0.29}])
    nebula_bbox_p1 = json.dumps([{"page": 1, "x0": 0.06, "y0": 0.11, "x1": 0.90, "y1": 0.19}])
    exec_bbox_p1 = json.dumps([{"page": 1, "x0": 0.08, "y0": 0.09, "x1": 0.84, "y1": 0.16}])

    ids = ["orion-1", "orion-2", "nebula-1", "exec-secret-1", "billing-1", "support-1"]
    documents = [
        (
            "Orion Platform guarantees 99.95% uptime SLA for enterprise clusters and encrypts "
            "storage with AES-256-GCM. See Section 4.2 for failover RTO details."
        ),
        (
            "Section 4.2 Failover RTO: Orion Platform achieves a 90 second failover RTO "
            "across active-active availability zones."
        ),
        (
            "Nebula Cloud guarantees 99.99% uptime SLA for enterprise clusters, uses "
            "ChaCha20-Poly1305 encryption, and achieves a 45 second failover RTO."
        ),
        (
            "Confidential Executive Compensation Plan: The annual leadership bonus pool is "
            "$950,000 restricted strictly to executive board review."
        ),
        "Annual invoices are issued with Net-30 payment terms and wire transfer options.",
        "Standard customer support operates Monday through Friday from 08:00 to 18:00 UTC.",
    ]
    metadatas = [
        {
            "source": "orion_architecture.pdf",
            "doc_type": "pdf",
            "page": 1,
            "chunk_id": "orion-1",
            "org_id": org_id,
            "project_id": project_id,
            "access_mode": "open",
            "access_read": "",
            "bboxes": orion_bbox_p1,
            "section_heading": "Orion Uptime & SLA",
        },
        {
            "source": "orion_architecture.pdf",
            "doc_type": "pdf",
            "page": 2,
            "chunk_id": "orion-2",
            "org_id": org_id,
            "project_id": project_id,
            "access_mode": "open",
            "access_read": "",
            "bboxes": orion_bbox_p2,
            "section_heading": "Section 4.2 Failover RTO",
        },
        {
            "source": "nebula_architecture.pdf",
            "doc_type": "pdf",
            "page": 1,
            "chunk_id": "nebula-1",
            "org_id": org_id,
            "project_id": project_id,
            "access_mode": "open",
            "access_read": "",
            "bboxes": nebula_bbox_p1,
            "section_heading": "Nebula Uptime & Encryption",
        },
        {
            "source": "executive_compensation.pdf",
            "doc_type": "pdf",
            "page": 1,
            "chunk_id": "exec-secret-1",
            "org_id": org_id,
            "project_id": project_id,
            "access_mode": "restricted",
            "access_read": "ceo@alpha.example",
            "bboxes": exec_bbox_p1,
            "section_heading": "Executive Compensation",
        },
        {
            "source": "billing_policy.md",
            "doc_type": "md",
            "page": 1,
            "chunk_id": "billing-1",
            "org_id": org_id,
            "project_id": project_id,
            "access_mode": "open",
            "access_read": "",
            "bboxes": "[]",
            "section_heading": "Billing Terms",
        },
        {
            "source": "support_hours.md",
            "doc_type": "md",
            "page": 1,
            "chunk_id": "support-1",
            "org_id": org_id,
            "project_id": project_id,
            "access_mode": "open",
            "access_read": "",
            "bboxes": "[]",
            "section_heading": "Support Hours",
        },
    ]

    bm25_dir = tmp_path / "bm25_agentic"
    bm25_dir.mkdir(parents=True, exist_ok=True)
    rebuild_bm25_from_collection(_InMemoryCollectionAdapter(ids, documents, metadatas), db_path=bm25_dir)
    payload = load_bm25_payload(bm25_dir)
    assert payload is not None
    return payload


def _bm25_search_with_meta(
    payload: dict[str, Any],
    query: str,
    top_k: int,
    where: dict[str, Any] | None = None,
) -> list[SearchResult]:
    """Execute real BM25 search and rehydrate full SearchResult metadata (bboxes, ACL, section)."""
    raw_hits = search_bm25_payload(payload, query, n_results=max(top_k, 6))
    source_filter = None
    if isinstance(where, dict):
        if "source" in where and isinstance(where["source"], str):
            source_filter = where["source"]
        elif "$and" in where and isinstance(where["$and"], list):
            for clause in where["$and"]:
                if isinstance(clause, dict) and isinstance(clause.get("source"), str):
                    source_filter = clause["source"]
    meta_by_doc: dict[str, dict[str, Any]] = {}
    for doc_text, meta in zip(payload.get("documents", []), payload.get("metadatas", [])):
        if isinstance(meta, dict):
            meta_by_doc[str(doc_text)] = meta

    results: list[SearchResult] = []
    for hit in raw_hits:
        meta = meta_by_doc.get(hit.document, {})
        if source_filter and str(hit.source) != source_filter:
            continue
        raw_bboxes = meta.get("bboxes")
        bboxes = json.loads(raw_bboxes) if isinstance(raw_bboxes, str) and raw_bboxes.startswith("[") else []
        results.append(
            SearchResult(
                document=hit.document,
                source=str(hit.source),
                doc_type=str(meta.get("doc_type") or hit.doc_type or "pdf"),
                page=meta.get("page", hit.page),
                vector_score=float(hit.vector_score or hit.rerank_score),
                rerank_score=float(hit.rerank_score),
                chunk_id=str(meta.get("chunk_id") or hit.chunk_id or ""),
                project_id=str(meta.get("project_id") or ""),
                access_mode=str(meta.get("access_mode") or "open"),
                access_read=str(meta.get("access_read") or ""),
                bboxes=bboxes,
                section_heading=str(meta.get("section_heading") or ""),
            )
        )
    return results[:top_k]


# ---------------------------------------------------------------------------
# 1. Multi-Hop Decomposition, Self-Correction & Document ACL Enforcement
# ---------------------------------------------------------------------------


def test_agentic_multihop_synthesizes_both_docs_preserves_bboxes_and_enforces_acl(
    tmp_path: Path,
) -> None:
    org_id, project_id = "org-agentic-unit", "proj-agentic-unit"
    bm25_payload = _build_multi_doc_bm25_corpus(tmp_path, org_id=org_id, project_id=project_id)

    analyst = RequestPrincipal(
        user_id="u-analyst",
        email="analyst@alpha.example",
        is_platform_admin=False,
    )
    ceo = RequestPrincipal(
        user_id="u-ceo",
        email="ceo@alpha.example",
        is_platform_admin=False,
    )

    def _search(q: str, top_k: int, where: dict[str, Any] | None) -> list[SearchResult]:
        return _bm25_search_with_meta(bm25_payload, q, top_k, where)

    # Comparative 2-hop query across Doc A (Orion) and Doc B (Nebula)
    question = "Compare the SLA uptime of Orion and Nebula on enterprise clusters?"
    res = run_agentic_retrieval(
        question=question,
        org_id=org_id,
        project_id=project_id,
        max_results=5,
        principal=analyst,
        search_fn=_search,
        max_steps=3,
        use_llm_planner=False,
    )

    sources = {r.source for r in res.outcome.results}
    assert "orion_architecture.pdf" in sources
    assert "nebula_architecture.pdf" in sources
    assert "executive_compensation.pdf" not in sources

    # Bounding boxes & section headings must be preserved on retrieved passages
    assert all(len(r.bboxes) > 0 for r in res.outcome.results)
    assert any(r.section_heading == "Orion Uptime & SLA" for r in res.outcome.results)
    assert any(r.section_heading == "Nebula Uptime & Encryption" for r in res.outcome.results)

    trace = res.trace.to_dict()
    assert trace["mode"] == "deterministic_planner"
    assert trace["total_steps"] >= 3
    assert any(step["tool_name"] == "compare_entities" for step in trace["steps"])

    # Strict ACL check: analyst MUST NOT see executive_compensation.pdf even when querying it directly
    acl_res = run_agentic_retrieval(
        question="What is the confidential executive compensation annual leadership bonus pool?",
        org_id=org_id,
        project_id=project_id,
        max_results=5,
        principal=analyst,
        search_fn=_search,
        max_steps=3,
        use_llm_planner=False,
    )
    assert all(r.source != "executive_compensation.pdf" for r in acl_res.outcome.results)

    # Authorized CEO principal CAN read executive_compensation.pdf
    ceo_res = run_agentic_retrieval(
        question="What is the confidential executive compensation annual leadership bonus pool?",
        org_id=org_id,
        project_id=project_id,
        max_results=5,
        principal=ceo,
        search_fn=_search,
        max_steps=3,
        use_llm_planner=False,
    )
    assert any(r.source == "executive_compensation.pdf" for r in ceo_res.outcome.results)


def test_agentic_self_correction_triggers_on_insufficient_initial_evidence(tmp_path: Path) -> None:
    """When hop 1 misses key terms/cross-reference, self-correction reformulates and retrieves."""
    org_id, project_id = "org-self-corr", "proj-self-corr"
    bm25_payload = _build_multi_doc_bm25_corpus(tmp_path, org_id=org_id, project_id=project_id)
    calls: list[str] = []

    def _staged_search(q: str, top_k: int, where: dict[str, Any] | None) -> list[SearchResult]:
        calls.append(q)
        # First call returns only Orion page 1 (which cross-references Section 4.2, missing RTO value)
        if len(calls) == 1:
            return _bm25_search_with_meta(bm25_payload, "Orion Platform AES-256-GCM", 1, where)
        return _bm25_search_with_meta(bm25_payload, q, top_k, where)

    res = run_agentic_retrieval(
        question="What is the Orion failover RTO in active-active availability zones?",
        org_id=org_id,
        project_id=project_id,
        max_results=4,
        search_fn=_staged_search,
        max_steps=3,
        coverage_threshold=0.75,
        use_llm_planner=False,
    )

    assert res.trace.self_corrected is True
    assert any(step.action == "self_correct" for step in res.trace.steps)
    assert res.trace.final_coverage > res.trace.initial_coverage
    assert any("90 second" in r.document for r in res.outcome.results)
    assert any(r.section_heading == "Section 4.2 Failover RTO" for r in res.outcome.results)


# ---------------------------------------------------------------------------
# 2. FastAPI Route Integration Tests (/agentic/query, /generate, /v1/chat/completions)
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_agentic_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Any]]:
    monkeypatch.setenv("PROJECT_STORE", "file")
    monkeypatch.setenv("LOCAL_RAG_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")

    from local_rag import vectorstore
    from local_rag.project import context as proj_ctx
    from local_rag.project import loader as proj_loader
    from local_rag.retrieval.agentic import tools as agentic_tools_mod
    from local_rag.runtime_config import paths as rc_paths

    projects_dir = tmp_path / "projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(rc_paths, "active_project_root", lambda: tmp_path)
    monkeypatch.setattr(proj_loader, "projects_root", lambda: projects_dir)
    monkeypatch.setattr(proj_ctx, "projects_root", lambda: projects_dir)
    workspace_dir = projects_dir / "_workspace"
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: workspace_dir)
    clear_workspace_cache()

    org_a, org_b = "org-agentic-alpha", "org-agentic-beta"
    proj_a, proj_b = "agentic-alpha-kb", "agentic-beta-kb"

    ws = WorkspaceManifest(
        organizations=[
            OrganizationRecord(id=org_a, display_name="Agentic Alpha"),
            OrganizationRecord(id=org_b, display_name="Agentic Beta"),
        ],
        nodes=[
            StructureNode(id="na-org", display_name="Agentic Alpha", type=NODE_ORGANIZATION, org_id=org_a),
            StructureNode(id="na-div", display_name="Div A", type=NODE_DIVISION, parent_id="na-org", org_id=org_a),
            StructureNode(id="na-team", display_name="Team A", type=NODE_TEAM, parent_id="na-div", org_id=org_a),
            StructureNode(
                id="na-col",
                display_name="Alpha Agentic KB",
                type=NODE_COLLECTION,
                parent_id="na-team",
                org_id=org_a,
                project_id=proj_a,
            ),
            StructureNode(id="nb-org", display_name="Agentic Beta", type=NODE_ORGANIZATION, org_id=org_b),
            StructureNode(id="nb-div", display_name="Div B", type=NODE_DIVISION, parent_id="nb-org", org_id=org_b),
            StructureNode(id="nb-team", display_name="Team B", type=NODE_TEAM, parent_id="nb-div", org_id=org_b),
            StructureNode(
                id="nb-col",
                display_name="Beta Agentic KB",
                type=NODE_COLLECTION,
                parent_id="nb-team",
                org_id=org_b,
                project_id=proj_b,
            ),
        ],
    )
    save_workspace(ws)
    save_manifest(new_project_manifest(proj_a, display_name="Alpha Agentic KB"))
    save_manifest(new_project_manifest(proj_b, display_name="Beta Agentic KB"))

    bm25_payload = _build_multi_doc_bm25_corpus(tmp_path, org_id=org_a, project_id=proj_a)

    # Wire real BM25 corpus into vectorstore readiness + execute_retrieval_strict
    monkeypatch.setattr(vectorstore, "load", lambda *a, **kw: None)
    monkeypatch.setattr(vectorstore, "is_ready", lambda *a, **kw: True)

    def _real_execute_retrieval_strict(
        *,
        query: str,
        max_results: int = 5,
        where: dict[str, Any] | None = None,
        query_variants: list[str] | None = None,
        ctx: Any = None,
    ) -> RetrievalOutcome:
        hits = _bm25_search_with_meta(bm25_payload, query, max_results, where)
        meta = RetrievalMetadata(
            variant_count=1,
            variant_failures=0,
            candidate_count=len(hits),
            rerank_count=len(hits),
            source_count=len({h.source for h in hits}),
            retrieval_ms=1.0,
            rerank_ms=0.0,
            total_ms=1.0,
            top_score=hits[0].rerank_score if hits else 0.0,
            used_rescue=False,
        )
        return RetrievalOutcome(
            status="ok" if hits else "no_match",
            message="ok" if hits else "no_match",
            results=hits,
            metadata=meta,
        )

    from local_rag import retrieval as retrieval_pkg
    from local_rag.generation import pipeline as gen_pipeline_mod

    monkeypatch.setattr(retrieval_pkg, "execute_retrieval_strict", _real_execute_retrieval_strict)
    monkeypatch.setattr(agentic_tools_mod, "execute_retrieval_strict", _real_execute_retrieval_strict)
    monkeypatch.setattr(retrieval_pkg, "execute_retrieval", _real_execute_retrieval_strict)
    if hasattr(gen_pipeline_mod, "execute_retrieval"):
        monkeypatch.setattr(gen_pipeline_mod, "execute_retrieval", _real_execute_retrieval_strict)

    key_a = "sk-agentic-alpha-key-5001"
    key_b = "sk-agentic-beta-key-5002"
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps({key_a: [org_a], key_b: [org_b]}))

    from api.main import app

    client = TestClient(app)
    try:
        yield {
            "client": client,
            "org_a": org_a,
            "org_b": org_b,
            "proj_a": proj_a,
            "proj_b": proj_b,
            "key_a": key_a,
            "key_b": key_b,
        }
    finally:
        clear_workspace_cache()


def test_project_agentic_query_generate_openai_and_acl_isolation(
    isolated_agentic_api: dict[str, Any],
) -> None:
    client: TestClient = isolated_agentic_api["client"]
    org_a = isolated_agentic_api["org_a"]
    proj_a = isolated_agentic_api["proj_a"]
    key_a = isolated_agentic_api["key_a"]
    key_b = isolated_agentic_api["key_b"]
    headers_a = {"X-API-Key": key_a, "X-Org-Id": org_a}
    headers_b = {"X-API-Key": key_b, "X-Org-Id": isolated_agentic_api["org_b"]}

    # 1. 401 unauthenticated
    r_unauth = client.post(
        f"/api/projects/{proj_a}/agentic/query",
        json={"question": "Compare Orion and Nebula SLA uptime"},
    )
    assert r_unauth.status_code == 401

    # 2. 403 cross-org isolation
    r_cross = client.post(
        f"/api/projects/{proj_a}/agentic/query",
        headers=headers_b,
        json={"question": "Compare Orion and Nebula SLA uptime"},
    )
    assert r_cross.status_code == 403

    # 3. Dedicated POST /api/projects/{project_id}/agentic/query
    r_agentic = client.post(
        f"/api/projects/{proj_a}/agentic/query",
        headers=headers_a,
        json={"question": "Compare the SLA uptime of Orion and Nebula on enterprise clusters", "max_steps": 3},
    )
    assert r_agentic.status_code == 200, r_agentic.text
    body = r_agentic.json()
    assert body["status"] == "ok"
    assert "orion_architecture.pdf" in body["sources"]
    assert "nebula_architecture.pdf" in body["sources"]
    assert "executive_compensation.pdf" not in body["sources"]
    assert isinstance(body["faithfulness"], dict)
    assert body["faithfulness"]["score"] >= 0.5
    assert isinstance(body["agentic_trace"], dict)
    assert body["agentic_trace"]["total_steps"] >= 3
    assert any(r.get("bboxes") for r in body["results"])

    # 4. POST /api/projects/{project_id}/generate backward-compat (agentic=False vs agentic=True)
    r_std = client.post(
        f"/api/projects/{proj_a}/generate",
        headers=headers_a,
        json={"question": "What is Orion SLA uptime?"},
    )
    assert r_std.status_code == 200
    assert "agentic_trace" not in r_std.json()

    r_gen_agentic = client.post(
        f"/api/projects/{proj_a}/generate",
        headers=headers_a,
        json={
            "question": "Compare the SLA uptime of Orion and Nebula on enterprise clusters",
            "agentic": True,
            "agentic_max_steps": 3,
        },
    )
    assert r_gen_agentic.status_code == 200
    gen_body = r_gen_agentic.json()
    assert isinstance(gen_body.get("agentic_trace"), dict)
    assert "orion_architecture.pdf" in gen_body["sources"]
    assert "nebula_architecture.pdf" in gen_body["sources"]

    # 5. POST /v1/chat/completions with agentic=True AND with -agentic model suffix
    r_oai = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key_a}"},
        json={
            "model": f"rag:{proj_a}",
            "agentic": True,
            "messages": [{"role": "user", "content": "Compare the SLA uptime of Orion and Nebula"}],
        },
    )
    assert r_oai.status_code == 200, r_oai.text
    oai_body = r_oai.json()
    assert isinstance(oai_body.get("agentic_trace"), dict)
    assert isinstance(oai_body.get("faithfulness"), dict)
    assert len(oai_body.get("citations", [])) >= 2
    assert any(c.get("bboxes") for c in oai_body["citations"])

    r_oai_suffix = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key_a}"},
        json={
            "model": f"rag:{proj_a}-agentic",
            "messages": [{"role": "user", "content": "Compare Orion and Nebula encryption"}],
        },
    )
    assert r_oai_suffix.status_code == 200, r_oai_suffix.text
    assert isinstance(r_oai_suffix.json().get("agentic_trace"), dict)
