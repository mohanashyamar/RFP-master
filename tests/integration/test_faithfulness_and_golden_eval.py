"""Unmocked integration tests for calibrated faithfulness scoring and Golden Dataset Evaluation."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from local_rag.eval.faithfulness import decompose_claims, evaluate_faithfulness
from local_rag.index.bm25_store import (
    load_bm25_payload,
    rebuild_bm25_from_collection,
    search_bm25_payload,
)
from local_rag.ingest.chunk_meta import chunk_item_to_index_meta
from local_rag.ingest.chunking import file_hash, process_file_chunks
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


# ---------------------------------------------------------------------------
# 1. Calibrated Claim-Level Faithfulness & Hallucination Scoring Tests
# ---------------------------------------------------------------------------


def test_faithfulness_scores_grounded_claims_high_and_low_risk() -> None:
    passages = [
        {
            "id": "chunk-sec-1",
            "source": "security_sla.md",
            "document": (
                "Acme Cloud guarantees 99.5% uptime SLA for enterprise clusters. "
                "The platform maintains SOC2 Type II compliance and supports SAML SSO authentication."
            ),
        }
    ]
    answer = (
        "# Security Overview\n"
        "Based on the provided documents:\n"
        "- Acme Cloud guarantees 99.5% uptime SLA for enterprise clusters.\n"
        "- The platform maintains SOC2 Type II compliance and supports SAML SSO authentication."
    )
    claims = decompose_claims(answer)
    assert len(claims) == 2

    report = evaluate_faithfulness(answer, passages)
    assert report.backend == "calibrated_claim_verifier"
    assert report.score >= 0.85
    assert report.hallucination_risk == "low"
    assert report.abstention_recommended is False
    assert len(report.claims) == 2
    assert all(c.verdict == "supported" for c in report.claims)
    assert report.claims[0].evidence_source == "security_sla.md"
    assert report.claims[0].evidence_quote


def test_faithfulness_catches_fabricated_numbers_entity_swaps_and_negations() -> None:
    passages = [
        {
            "id": "chunk-sec-1",
            "source": "security_sla.md",
            "document": (
                "Acme Cloud guarantees 99.5% uptime SLA with $12M cyber insurance coverage. "
                "Data centers are hosted in Frankfurt with SOC2 compliance and SAML SSO enabled."
            ),
        }
    ]

    # Fabricated numbers (99.99% and $50M instead of 99.5% and $12M)
    num_report = evaluate_faithfulness(
        "Acme Cloud guarantees 99.99% uptime SLA with $50M cyber insurance coverage.",
        passages,
    )
    assert num_report.hallucination_risk == "high"
    assert num_report.abstention_recommended is True
    assert num_report.score < 0.45
    assert num_report.claims[0].verdict == "unsupported"

    # Entity swap (Tokyo + HIPAA instead of Frankfurt + SOC2)
    ent_report = evaluate_faithfulness(
        "Data centers are hosted in Tokyo with HIPAA compliance.",
        passages,
    )
    assert ent_report.hallucination_risk == "high"
    assert ent_report.score < 0.45
    assert ent_report.claims[0].verdict == "unsupported"

    # Negation / polarity flip (does not enable SAML SSO)
    neg_report = evaluate_faithfulness(
        "Acme Cloud does not enable SAML SSO in Frankfurt data centers.",
        passages,
    )
    assert neg_report.hallucination_risk == "high"
    assert neg_report.score < 0.3
    assert neg_report.claims[0].verdict == "unsupported"


def test_faithfulness_handles_honest_abstention_without_false_alarm() -> None:
    report = evaluate_faithfulness(
        "Information not found in knowledge base.",
        [{"id": "c1", "source": "doc.md", "document": "Unrelated text."}],
    )
    assert report.score == 1.0
    assert report.hallucination_risk == "low"
    assert report.abstention_recommended is False
    assert report.claims == []


# ---------------------------------------------------------------------------
# 2. Golden Dataset Evaluation & Regression Suite Integration Tests
# ---------------------------------------------------------------------------


@pytest.fixture
def isolated_eval_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Any]]:
    monkeypatch.setenv("PROJECT_STORE", "file")
    monkeypatch.setenv("LOCAL_RAG_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")

    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.project import context as proj_ctx
    from local_rag.project import loader as proj_loader
    from local_rag.project.context import get_active_project_id, set_active_project_id
    from local_rag.runtime_config import paths as rc_paths

    projects_dir = tmp_path / "projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(rc_paths, "active_project_root", lambda: tmp_path)
    monkeypatch.setattr(proj_loader, "projects_root", lambda: projects_dir)
    monkeypatch.setattr(proj_ctx, "projects_root", lambda: projects_dir)
    workspace_dir = projects_dir / "_workspace"
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: workspace_dir)
    clear_workspace_cache()

    org_a, org_b = "org-eval-alpha", "org-eval-beta"
    proj_a, proj_b = "eval-alpha-kb", "eval-beta-kb"

    ws = WorkspaceManifest(
        organizations=[
            OrganizationRecord(id=org_a, display_name="Eval Alpha"),
            OrganizationRecord(id=org_b, display_name="Eval Beta"),
        ],
        nodes=[
            StructureNode(id="n-org-a", display_name="Eval Alpha", type=NODE_ORGANIZATION, org_id=org_a),
            StructureNode(id="n-div-a", display_name="Div A", type=NODE_DIVISION, parent_id="n-org-a", org_id=org_a),
            StructureNode(id="n-team-a", display_name="Team A", type=NODE_TEAM, parent_id="n-div-a", org_id=org_a),
            StructureNode(
                id="n-col-a",
                display_name="Alpha Eval KB",
                type=NODE_COLLECTION,
                parent_id="n-team-a",
                org_id=org_a,
                project_id=proj_a,
            ),
            StructureNode(id="n-org-b", display_name="Eval Beta", type=NODE_ORGANIZATION, org_id=org_b),
            StructureNode(id="n-div-b", display_name="Div B", type=NODE_DIVISION, parent_id="n-org-b", org_id=org_b),
            StructureNode(id="n-team-b", display_name="Team B", type=NODE_TEAM, parent_id="n-div-b", org_id=org_b),
            StructureNode(
                id="n-col-b",
                display_name="Beta Eval KB",
                type=NODE_COLLECTION,
                parent_id="n-team-b",
                org_id=org_b,
                project_id=proj_b,
            ),
        ],
    )
    save_workspace(ws)
    save_manifest(new_project_manifest(proj_a, display_name="Alpha Eval KB"))
    save_manifest(new_project_manifest(proj_b, display_name="Beta Eval KB"))

    # Create real documents and build a real BM25 sidecar index for proj_a
    uploads_a = project_uploads_dir(proj_a)
    uploads_a.mkdir(parents=True, exist_ok=True)
    doc_sla = uploads_a / "sla_policy.md"
    doc_sla.write_text(
        "# Enterprise SLA Policy\n\n"
        "Acme Cloud guarantees 99.5% uptime SLA across all production regions. "
        "Critical P1 incidents receive a 15-minute initial response time.\n",
        encoding="utf-8",
    )
    doc_sec = uploads_a / "security_controls.md"
    doc_sec.write_text(
        "# Security Controls\n\n"
        "All tenant databases enforce PostgreSQL Row Level Security and TLS 1.3 encryption in transit. "
        "SAML SSO and TOTP MFA are enabled for every enterprise workspace.\n",
        encoding="utf-8",
    )

    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict[str, Any]] = []

    org_tok = set_active_org_id(org_a)
    prev_proj = get_active_project_id()
    set_active_project_id(proj_a)
    try:
        doc_billing = uploads_a / "billing_faq.md"
        doc_billing.write_text(
            "# Billing FAQ\n\n"
            "Annual enterprise invoices are issued on the first business day of the contract year with Net-30 terms.\n",
            encoding="utf-8",
        )
        for doc_path in (doc_sla, doc_sec, doc_billing):
            chunks = process_file_chunks(str(doc_path))
            h = file_hash(doc_path)
            for idx, ch in enumerate(chunks):
                ids.append(f"{doc_path.stem}-{idx}")
                text_val = str(ch.get("embed_text") or ch.get("document") or ch.get("text") or "")
                assert text_val.strip()
                documents.append(text_val)
                meta = chunk_item_to_index_meta(
                    ch,
                    source=doc_path.name,
                    file_type="md",
                    doc_hash=h,
                    ingested_at="2026-12-25T00:00:00Z",
                    chunk_index=idx,
                    scope_fields={"org_id": org_a, "project_id": proj_a},
                )
                meta["org_id"] = org_a
                meta["project_id"] = proj_a
                metadatas.append(meta)
        bm25_dir = tmp_path / "bm25_idx"
        bm25_dir.mkdir(parents=True, exist_ok=True)
        rebuild_bm25_from_collection(_InMemoryCollectionAdapter(ids, documents, metadatas), db_path=bm25_dir)
        bm25_payload = load_bm25_payload(bm25_dir)
    finally:
        set_active_project_id(prev_proj)
        reset_active_org_id(org_tok)

    assert bm25_payload is not None

    # Wire real BM25 search into project_search so the eval API executes real BM25 retrieval
    # without requiring an external vector DB daemon.
    from api.services import project_search as project_search_mod

    def _real_bm25_project_search(project_id: str, req: Any) -> dict[str, Any]:
        if project_id != proj_a:
            return {"query": req.query, "results": [], "status": "ok", "metadata": {}}
        hits = search_bm25_payload(bm25_payload, req.query, n_results=req.max_results)
        rows = [
            {
                "id": f"bm25-{i}",
                "document": h.document,
                "source": h.source,
                "page": h.page,
                "vector_score": 0.0,
                "rerank_score": float(h.rerank_score),
                "doc_type": h.doc_type,
            }
            for i, h in enumerate(hits)
        ]
        return {"query": req.query, "results": rows, "status": "ok", "metadata": {}}

    monkeypatch.setattr(project_search_mod, "run_project_search", _real_bm25_project_search)

    key_a = "sk-eval-alpha-key-1001"
    key_b = "sk-eval-beta-key-2002"
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps({key_a: [org_a], key_b: [org_b]}))

    try:
        yield {
            "org_a": org_a,
            "org_b": org_b,
            "proj_a": proj_a,
            "proj_b": proj_b,
            "key_a": key_a,
            "key_b": key_b,
        }
    finally:
        clear_workspace_cache()


def test_golden_eval_full_lifecycle_metrics_regression_and_acl(
    isolated_eval_env: dict[str, Any],
) -> None:
    from api.main import app

    org_a = isolated_eval_env["org_a"]
    org_b = isolated_eval_env["org_b"]
    proj_a = isolated_eval_env["proj_a"]
    headers_a = {"X-API-Key": isolated_eval_env["key_a"], "X-Org-Id": org_a}
    headers_b = {"X-API-Key": isolated_eval_env["key_b"], "X-Org-Id": org_b}

    client = TestClient(app)

    # 1. Auth enforcement: 401 unauthenticated
    unauth = client.get(f"/api/projects/{proj_a}/eval/datasets")
    assert unauth.status_code == 401

    # 2. Cross-org isolation: 403 from Org B
    cross_org = client.get(f"/api/projects/{proj_a}/eval/datasets", headers=headers_b)
    assert cross_org.status_code == 403

    # 3. Create golden dataset
    create_res = client.post(
        f"/api/projects/{proj_a}/eval/datasets",
        headers=headers_a,
        json={"name": "Security & SLA Golden Set", "description": "Core regression suite"},
    )
    assert create_res.status_code == 201, create_res.text
    dataset = create_res.json()
    dataset_id = dataset["dataset_id"]
    assert dataset["org_id"] == org_a
    assert dataset["project_id"] == proj_a

    # 4. Bulk import Q&A items
    import_res = client.post(
        f"/api/projects/{proj_a}/eval/datasets/{dataset_id}/items",
        headers=headers_a,
        json={
            "items": [
                {
                    "question": "What uptime SLA does Acme Cloud guarantee for production regions?",
                    "expected_answer": "Acme Cloud guarantees 99.5% uptime SLA across all production regions.",
                    "expected_sources": ["sla_policy.md"],
                    "tags": ["sla"],
                },
                {
                    "question": "Which encryption and database isolation controls are enforced?",
                    "expected_answer": "PostgreSQL Row Level Security and TLS 1.3 encryption in transit.",
                    "expected_sources": ["security_controls.md"],
                    "tags": ["security"],
                },
            ]
        },
    )
    assert import_res.status_code == 201, import_res.text
    assert import_res.json()["added"] == 2

    # 5. List and get dataset
    list_res = client.get(f"/api/projects/{proj_a}/eval/datasets", headers=headers_a)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["datasets"][0]["item_count"] == 2

    get_res = client.get(f"/api/projects/{proj_a}/eval/datasets/{dataset_id}", headers=headers_a)
    assert get_res.status_code == 200
    assert len(get_res.json()["items"]) == 2

    # 6. Trigger Run 1 against real BM25 retrieval + extractive answer synthesis
    run1_res = client.post(
        f"/api/projects/{proj_a}/eval/datasets/{dataset_id}/runs",
        headers=headers_a,
        json={"top_k": 5, "synthesize_answers": True, "min_recall": 0.5, "min_faithfulness": 0.6},
    )
    assert run1_res.status_code == 201, run1_res.text
    run1 = run1_res.json()
    m1 = run1["metrics"]
    assert m1["hit_at_k"] == 1.0
    assert m1["recall_at_k"] == 1.0
    assert m1["mrr"] > 0.5
    assert m1["ndcg_at_k"] > 0.5
    assert m1["faithfulness_score"] >= 0.7
    assert m1["latency_p50_ms"] >= 0.0
    assert m1["latency_p95_ms"] >= m1["latency_p50_ms"]
    assert run1["gate"]["passed"] is True
    assert run1["regression_delta"] is None
    assert len(run1["items"]) == 2
    assert all(it["passed"] is True for it in run1["items"])

    # 7. Add a missing-document question and trigger Run 2 -> verify regression delta
    add_hard = client.post(
        f"/api/projects/{proj_a}/eval/datasets/{dataset_id}/items",
        headers=headers_a,
        json={
            "items": [
                {
                    "question": "What is the quantum teleportation refund schedule?",
                    "expected_answer": "Refunds are processed in 3 days.",
                    "expected_sources": ["nonexistent_refund_policy.pdf"],
                }
            ]
        },
    )
    assert add_hard.status_code == 201
    hard_item_id = add_hard.json()["items"][0]["item_id"]

    run2_res = client.post(
        f"/api/projects/{proj_a}/eval/datasets/{dataset_id}/runs",
        headers=headers_a,
        json={"top_k": 5, "synthesize_answers": True, "min_recall": 0.5, "min_faithfulness": 0.6},
    )
    assert run2_res.status_code == 201, run2_res.text
    run2 = run2_res.json()
    delta = run2["regression_delta"]
    assert delta is not None
    assert delta["previous_run_id"] == run1["run_id"]
    assert delta["recall_at_k_delta"] < -0.2
    assert delta["regressed"] is True

    # 8. List runs & fetch detailed run report + cross-org 403 on run detail
    runs_list = client.get(f"/api/projects/{proj_a}/eval/runs?dataset_id={dataset_id}", headers=headers_a)
    assert runs_list.status_code == 200
    assert runs_list.json()["total"] == 2

    run_detail = client.get(f"/api/projects/{proj_a}/eval/runs/{run2['run_id']}", headers=headers_a)
    assert run_detail.status_code == 200
    assert len(run_detail.json()["items"]) == 3

    cross_run = client.get(f"/api/projects/{proj_a}/eval/runs/{run2['run_id']}", headers=headers_b)
    assert cross_run.status_code == 403

    # 9. Delete item and dataset
    del_item = client.delete(
        f"/api/projects/{proj_a}/eval/datasets/{dataset_id}/items/{hard_item_id}",
        headers=headers_a,
    )
    assert del_item.status_code == 200
    assert del_item.json()["deleted"] is True

    del_ds = client.delete(f"/api/projects/{proj_a}/eval/datasets/{dataset_id}", headers=headers_a)
    assert del_ds.status_code == 200
    assert del_ds.json()["deleted"] is True
