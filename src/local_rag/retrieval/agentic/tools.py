"""Safe, bounded, ACL-enforced retrieval tools for agentic multi-hop search."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from local_rag.core.context import RAGContext
from local_rag.index.types import SearchResult
from local_rag.retrieval import execute_retrieval_strict
from local_rag.security.document_acl import principal_may_read_chunk
from local_rag.security.request_principal import RequestPrincipal, get_request_principal

SearchFn = Callable[[str, int, dict[str, Any] | None], list[SearchResult]]

_PAGE_NUM_RE = re.compile(r"\b(?:page|p\.?)\s*(\d+)\b", re.IGNORECASE)


def _merge_where_filter(
    base_where: dict[str, Any] | None,
    extra: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not base_where and not extra:
        return None
    if not extra:
        return dict(base_where) if base_where else None
    if not base_where:
        return dict(extra)
    return {"$and": [dict(base_where), dict(extra)]}


def _interleave_dual_hits(
    hits_a: list[SearchResult],
    hits_b: list[SearchResult],
    *,
    top_k: int,
) -> list[SearchResult]:
    """Interleave entity A and entity B hits so neither entity drowns out the other."""
    merged: list[SearchResult] = []
    seen: set[tuple[str, str, str]] = set()
    max_len = max(len(hits_a), len(hits_b))
    for i in range(max_len):
        for pool in (hits_a, hits_b):
            if i >= len(pool):
                continue
            hit = pool[i]
            key = (hit.source, hit.chunk_id or str(hit.page), (hit.document or "")[:96])
            if key in seen:
                continue
            seen.add(key)
            merged.append(hit)
            if len(merged) >= top_k:
                return merged
    return merged


class AgenticToolRegistry:
    """Bounded retrieval tool registry that strictly preserves org/project/document ACLs."""

    def __init__(
        self,
        *,
        org_id: str,
        project_id: str | None = None,
        where: dict[str, Any] | None = None,
        principal: RequestPrincipal | None = None,
        rag_ctx: RAGContext | None = None,
        search_fn: SearchFn | None = None,
    ) -> None:
        self.org_id = org_id
        self.project_id = project_id
        self.where = where
        self.principal = principal if principal is not None else get_request_principal()
        self.rag_ctx = rag_ctx
        self._search_fn = search_fn

    def _filter_acl(self, results: list[SearchResult]) -> list[SearchResult]:
        """Defense-in-depth document ACL enforcement on every tool return."""
        allowed: list[SearchResult] = []
        for hit in results:
            if principal_may_read_chunk(
                access_mode=str(getattr(hit, "access_mode", "open") or "open"),
                access_read=str(getattr(hit, "access_read", "") or ""),
                principal=self.principal,
            ):
                allowed.append(hit)
        return allowed

    def _raw_search(
        self,
        query: str,
        *,
        top_k: int,
        where: dict[str, Any] | None = None,
    ) -> list[SearchResult]:
        bounded_k = max(1, min(int(top_k), 20))
        effective_where = where if where is not None else self.where
        if self._search_fn is not None:
            hits = self._search_fn(query, bounded_k, effective_where)
            return self._filter_acl(list(hits))

        outcome = execute_retrieval_strict(
            query=query,
            max_results=bounded_k,
            where=effective_where,
            ctx=self.rag_ctx,
        )
        return self._filter_acl(list(outcome.results))

    def search_passages(
        self,
        query: str,
        *,
        top_k: int = 5,
        doc_filter: str | None = None,
    ) -> list[SearchResult]:
        """Hybrid/BM25 retrieval preserving bounding boxes, pages, and section headings."""
        cleaned = (query or "").strip()
        if not cleaned:
            return []
        doc_clean = (doc_filter or "").strip()
        where = self.where
        if doc_clean:
            where = _merge_where_filter(self.where, {"source": {"$eq": doc_clean}})
        hits = self._raw_search(cleaned, top_k=top_k, where=where)
        if doc_clean and not hits:
            # Fallback to substring source match when caller passes partial filename
            broad = self._raw_search(cleaned, top_k=max(top_k * 2, 10), where=self.where)
            doc_low = doc_clean.lower()
            hits = [h for h in broad if doc_low in (h.source or "").lower()][:top_k]
        return hits

    def fetch_document_section(
        self,
        doc_name: str,
        section_heading_or_page: str | int,
        *,
        top_k: int = 5,
    ) -> list[SearchResult]:
        """Targeted drill-down when a hit or question references a section, page, or table."""
        doc_clean = (doc_name or "").strip()
        sec_str = str(section_heading_or_page or "").strip()
        query = f"{doc_clean} {sec_str}".strip()
        if not query:
            return []

        broad_k = max(int(top_k) * 3, 12)
        where = _merge_where_filter(self.where, {"source": {"$eq": doc_clean}}) if doc_clean else self.where
        candidates = self._raw_search(query, top_k=broad_k, where=where)
        if doc_clean and not candidates:
            candidates = self._raw_search(query, top_k=broad_k, where=self.where)
            doc_low = doc_clean.lower()
            doc_filtered = [h for h in candidates if doc_low in (h.source or "").lower()]
            if doc_filtered:
                candidates = doc_filtered

        page_match = _PAGE_NUM_RE.search(sec_str)
        target_page = page_match.group(1) if page_match else (sec_str if sec_str.isdigit() else None)
        sec_low = sec_str.lower()

        prioritized: list[SearchResult] = []
        secondary: list[SearchResult] = []
        for hit in candidates:
            heading_low = str(getattr(hit, "section_heading", "") or "").lower()
            doc_text_low = (hit.document or "").lower()
            page_str = str(hit.page) if hit.page is not None else ""
            if (
                (target_page and page_str == target_page)
                or (sec_low and sec_low in heading_low)
                or (sec_low and sec_low in doc_text_low)
            ):
                prioritized.append(hit)
            else:
                secondary.append(hit)
        return (prioritized + secondary)[: max(1, min(int(top_k), 20))]

    def compare_entities(
        self,
        entity_a: str,
        entity_b: str,
        *,
        topic: str = "",
        top_k: int = 5,
    ) -> list[SearchResult]:
        """Dual-query retrieval for comparative questions across two entities."""
        a = (entity_a or "").strip()
        b = (entity_b or "").strip()
        t = (topic or "").strip()
        if not a and not b:
            return []
        per_side = max(2, min((int(top_k) + 1) // 2 + 1, 10))
        query_a = f"{a} {t}".strip()
        query_b = f"{b} {t}".strip()
        hits_a = self._raw_search(query_a, top_k=per_side) if query_a else []
        hits_b = self._raw_search(query_b, top_k=per_side) if query_b else []
        return _interleave_dual_hits(hits_a, hits_b, top_k=max(1, min(int(top_k), 20)))

    def execute(
        self,
        tool_name: str,
        *,
        query: str,
        params: dict[str, Any] | None = None,
        top_k: int = 5,
    ) -> list[SearchResult]:
        """Dispatch a planned tool call safely."""
        p = params or {}
        if tool_name == "compare_entities":
            return self.compare_entities(
                str(p.get("entity_a") or ""),
                str(p.get("entity_b") or ""),
                topic=str(p.get("topic") or ""),
                top_k=top_k,
            )
        if tool_name == "fetch_document_section":
            return self.fetch_document_section(
                str(p.get("doc_name") or ""),
                p.get("section_heading_or_page") or query,
                top_k=top_k,
            )
        return self.search_passages(
            str(p.get("query") or query),
            top_k=top_k,
            doc_filter=p.get("doc_filter"),
        )
