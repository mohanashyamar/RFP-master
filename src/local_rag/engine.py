"""
local_rag.engine
----------------
Public retrieval lifecycle API for product teams.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from local_rag import reranker, vectorstore
from local_rag.formatters import compile_xml_context
from local_rag.retrieval import RetrievalOutcome, execute_retrieval
from local_rag.settings import Settings, get_settings


@dataclass
class RetrievalEngine:
    """Loads indexes once and runs the shared retrieval pipeline."""

    _bootstrapped: bool = False
    _settings: Settings | None = None

    @classmethod
    def from_env(cls) -> RetrievalEngine:
        return cls.from_settings(get_settings())

    @classmethod
    def from_settings(cls, settings: Settings) -> RetrievalEngine:
        return cls(_settings=settings)

    def bootstrap(self) -> bool:
        ok1 = vectorstore.load()
        ok2 = reranker.preload()
        self._bootstrapped = bool(ok1 and ok2 and vectorstore.is_ready())
        return self._bootstrapped

    def is_ready(self) -> bool:
        return self._bootstrapped and vectorstore.is_ready()

    def search(
        self,
        query: str,
        *,
        max_results: int = 10,
        filter_source: str | None = None,
        filter_doc_type: str | None = None,
    ) -> RetrievalOutcome:
        if not self.is_ready():
            raise RuntimeError("RetrievalEngine not bootstrapped. Call bootstrap() first.")
        where = None
        if filter_source or filter_doc_type:
            conditions: list[dict[str, Any]] = []
            if filter_source:
                conditions.append({"source": {"$eq": filter_source}})
            if filter_doc_type:
                conditions.append({"type": {"$eq": filter_doc_type.lower()}})
            where = {"$and": conditions} if len(conditions) > 1 else conditions[0]
        return execute_retrieval(query=query, max_results=max_results, where=where)

    def format_context(self, results: list[Any]) -> str:
        return compile_xml_context(results)

    def status(self) -> vectorstore.KBStatus:
        return vectorstore.status()

    def shutdown(self) -> None:
        self._bootstrapped = False
