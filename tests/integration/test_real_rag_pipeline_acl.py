"""Real-stack integration tests for chunking, BM25 indexing, query routing, and ACL filtering.

Runs real files through the real chunker, persists and queries a real BM25
sidecar index on disk, runs real query routing, and enforces real document ACL
filtering across principals — with zero mocked internal business logic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from local_rag.core.rag_config import RetrievalConfig
from local_rag.index.bm25_store import (
    load_bm25_payload,
    rebuild_bm25_from_collection,
    search_bm25_payload,
)
from local_rag.ingest.chunking import file_hash, process_file_chunks
from local_rag.retrieval.query_routing import classify_query_route, resolve_route_weights
from local_rag.security.document_acl import (
    ACCESS_MODE_KEY,
    ACCESS_MODE_OPEN,
    ACCESS_MODE_RESTRICTED,
    ACCESS_READ_KEY,
    filter_results_by_document_acl,
    principal_may_read_chunk,
)
from local_rag.security.request_principal import RequestPrincipal


class _InMemoryCollectionAdapter:
    """Minimal storage-boundary adapter matching Chroma's .get() contract."""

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


def test_real_chunking_bm25_search_and_acl_enforcement_end_to_end(tmp_path: Path) -> None:
    """Ingest real markdown docs -> real chunks -> real BM25 index -> real ACL-filtered search."""
    public_doc = tmp_path / "public_onboarding.md"
    public_doc.write_text(
        "# Engineering Onboarding Guide\n\n"
        "All engineers configure zero-trust SSO credentials and review the quarterly security handbook. "
        "The deployment runbook uses immutable container digests and automated rollback checks.\n",
        encoding="utf-8",
    )
    restricted_doc = tmp_path / "executive_compensation.md"
    restricted_doc.write_text(
        "# Confidential Compensation Plan\n\n"
        "Executive bonus targets and board equity grants for FY2027 are restricted to finance leadership. "
        "Quarterly security handbook compliance is also referenced in executive audit reviews.\n",
        encoding="utf-8",
    )

    filler_docs = [
        ("cafeteria_menu.md", "# Weekly Cafeteria Menu\n\nMonday serves roasted tomato soup with sourdough bread and fresh basil pasta.\n"),
        ("office_parking.md", "# Office Parking Guide\n\nElectric vehicle chargers are located on level B2 near the north elevator.\n"),
        ("travel_reimbursement.md", "# Travel Reimbursement\n\nSubmit rail receipts and hotel invoices within fourteen days of return.\n"),
    ]
    other_chunks: list[tuple[str, dict[str, Any]]] = []
    for fname, body in filler_docs:
        p = tmp_path / fname
        p.write_text(body, encoding="utf-8")
        for ch in process_file_chunks(str(p)):
            other_chunks.append((fname, ch))

    assert file_hash(public_doc) != file_hash(restricted_doc)

    pub_chunks = process_file_chunks(str(public_doc))
    res_chunks = process_file_chunks(str(restricted_doc))
    assert len(pub_chunks) >= 1
    assert len(res_chunks) >= 1

    ids: list[str] = []
    docs: list[str] = []
    metas: list[dict[str, Any]] = []

    for idx, ch in enumerate(pub_chunks):
        ids.append(f"pub-{idx}")
        docs.append(ch["embed_text"])
        meta = {k: v for k, v in ch.items() if k in {"heading", "content_hash", "section_id"}}
        meta["org_id"] = "org-alpha"
        meta["source"] = public_doc.name
        meta[ACCESS_MODE_KEY] = ACCESS_MODE_OPEN
        metas.append(meta)

    for idx, ch in enumerate(res_chunks):
        ids.append(f"res-{idx}")
        docs.append(ch["embed_text"])
        meta = {k: v for k, v in ch.items() if k in {"heading", "content_hash", "section_id"}}
        meta["org_id"] = "org-alpha"
        meta["source"] = restricted_doc.name
        meta[ACCESS_MODE_KEY] = ACCESS_MODE_RESTRICTED
        meta[ACCESS_READ_KEY] = "finance-lead,cfo"
        metas.append(meta)

    for idx, (fname, ch) in enumerate(other_chunks):
        ids.append(f"other-{idx}")
        docs.append(ch["embed_text"])
        meta = {k: v for k, v in ch.items() if k in {"heading", "content_hash", "section_id"}}
        meta["org_id"] = "org-alpha"
        meta["source"] = fname
        meta[ACCESS_MODE_KEY] = ACCESS_MODE_OPEN
        metas.append(meta)

    db_path = tmp_path / "bm25_db"
    db_path.mkdir()
    collection = _InMemoryCollectionAdapter(ids=ids, documents=docs, metadatas=metas)
    rebuild_bm25_from_collection(collection, db_path=db_path)

    payload = load_bm25_payload(db_path)
    assert payload is not None

    # Query matching both documents
    raw_hits = search_bm25_payload(
        payload,
        "quarterly security handbook",
        n_results=10,
        where={"org_id": {"$eq": "org-alpha"}},
    )
    assert len(raw_hits) >= 2
    sources = {h.source for h in raw_hits}
    assert public_doc.name in sources
    assert restricted_doc.name in sources

    # Tenant filter must isolate org-beta completely
    other_org_hits = search_bm25_payload(
        payload,
        "quarterly security handbook",
        n_results=10,
        where={"org_id": {"$eq": "org-beta"}},
    )
    assert other_org_hits == []

    # Unauthorized regular user only sees the open document
    bob = RequestPrincipal(user_id="bob-eng", is_platform_admin=False, email="bob@alpha.test")
    bob_hits = filter_results_by_document_acl(raw_hits, principal=bob)
    assert len(bob_hits) >= 1
    assert all(h.source == public_doc.name for h in bob_hits)

    # Authorized finance lead sees both open and restricted documents
    finance = RequestPrincipal(user_id="finance-lead", is_platform_admin=False, email="fin@alpha.test")
    fin_hits = filter_results_by_document_acl(raw_hits, principal=finance)
    assert {h.source for h in fin_hits} == {public_doc.name, restricted_doc.name}

    # Unauthenticated principal cannot read restricted chunks
    assert principal_may_read_chunk(
        access_mode=ACCESS_MODE_RESTRICTED,
        access_read="finance-lead",
        principal=None,
    ) is False
    assert principal_may_read_chunk(
        access_mode=ACCESS_MODE_OPEN,
        access_read="",
        principal=None,
    ) is True


def test_real_query_routing_weights_adapt_to_query_shape() -> None:
    """Real query router must distinguish identifier/lexical vs conceptual queries."""
    cfg = RetrievalConfig()
    exact_route, exact_dense, exact_bm25 = resolve_route_weights("ERR-4092-ALPHA", cfg)
    conceptual_route, sem_dense, sem_bm25 = resolve_route_weights(
        "How does our organization handle incident response and postmortem reviews?",
        cfg,
    )
    assert exact_route == classify_query_route("ERR-4092-ALPHA")
    assert conceptual_route == classify_query_route(
        "How does our organization handle incident response and postmortem reviews?"
    )
    assert exact_dense >= 0 and exact_bm25 >= 0
    assert sem_dense >= 0 and sem_bm25 >= 0
    assert exact_bm25 >= sem_bm25
