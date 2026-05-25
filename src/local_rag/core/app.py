"""Application lifecycle: startup, shutdown, hooks, and pipeline accessors."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from local_rag.core.active_context import clear_active_context, set_active_context
from local_rag.core.config_builder import get_active_rag_config
from local_rag.core.context import RAGContext
from local_rag.core.context_builder import RAGContextBuilder
from local_rag.core.rag_config import RAGConfig
from local_rag.engine import RetrievalEngine
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.types import IngestResult
from local_rag.retrieval import RetrievalOutcome
from local_rag.runtime.bootstrap import bootstrap_runtime


class RAGApp:
    """Single startup/shutdown controller for API, MCP, and CLI."""

    def __init__(self, config: RAGConfig | None = None) -> None:
        self._config = config
        self._context: RAGContext | None = None
        self._started = False
        self._engine: RetrievalEngine | None = None
        self._hooks: dict[str, list[Callable[..., Any]]] = {
            "before_startup": [],
            "after_startup": [],
            "before_shutdown": [],
            "after_shutdown": [],
            "before_ingest": [],
            "after_ingest": [],
            "before_search": [],
            "after_search": [],
        }

    def on(self, event: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
            self._hooks.setdefault(event, []).append(fn)
            return fn
        return decorator

    def _fire(self, event: str, *args: Any, **kwargs: Any) -> None:
        for fn in self._hooks.get(event, []):
            fn(*args, **kwargs)

    def startup(self, *, apply_active_project: bool = True) -> bool:
        self._fire("before_startup")
        bootstrap_runtime(apply_active_project=apply_active_project)
        cfg = self._config or get_active_rag_config()
        from local_rag.models.startup import ensure_local_models
        from local_rag.runtime_config.state import get_active_manifest
        active = get_active_manifest()
        manifest_dict = active.to_dict() if active is not None else {}
        try:
            ensure_local_models(
                manifest_dict,
                embedding_model=cfg.models.embedding_model,
                reranker_model=cfg.models.reranker_model,
            )
        except RuntimeError as exc:
            from local_rag.logger import log
            log.error(f"[RAGApp] {exc}")
            self._started = False
            self._fire("after_startup", False)
            return False
        self._context = RAGContextBuilder.from_config(cfg)
        set_active_context(self._context)
        self._engine = RetrievalEngine.from_context(self._context)
        ok = self._engine.bootstrap()
        self._started = ok
        self._fire("after_startup", ok)
        return ok

    def shutdown(self) -> None:
        self._fire("before_shutdown")
        if self._engine is not None:
            self._engine.shutdown()
        self._engine = None
        self._context = None
        self._started = False
        clear_active_context()
        self._fire("after_shutdown")

    def health(self) -> dict[str, Any]:
        from local_rag.health import probe_health

        if not self._started or self._context is None:
            return probe_health(None, use_active_context=False).to_dict()
        return probe_health(self._context).to_dict()

    @property
    def context(self) -> RAGContext:
        if not self._started or self._context is None:
            raise RuntimeError("Call startup() first.")
        return self._context

    def retrieval_engine(self) -> RetrievalEngine:
        if self._engine is None:
            raise RuntimeError("Call startup() first.")
        return self._engine

    def ingest_pipeline(self) -> IngestPipeline:
        inner = IngestPipeline.from_context(self.context)
        app = self

        class _HookedIngestPipeline(IngestPipeline):
            def run(
                self,
                files: Iterable[str | Path],
                *,
                clean_first: bool = False,
                formats: list[str] | None = None,
                on_progress: Callable[[str, int, int], None] | None = None,
            ) -> IngestResult:
                paths = list(files)
                app._fire("before_ingest", paths, clean_first=clean_first, formats=formats)
                result = inner.run(
                    paths,
                    clean_first=clean_first,
                    formats=formats,
                    on_progress=on_progress,
                )
                app._fire("after_ingest", result)
                return result

        hooked = _HookedIngestPipeline()
        hooked._ctx = inner._ctx
        return hooked

    def search(
        self,
        query: str,
        *,
        max_results: int = 10,
        filter_source: str | None = None,
        filter_doc_type: str | None = None,
    ) -> RetrievalOutcome:
        self._fire("before_search", query)
        outcome = self.retrieval_engine().search(
            query,
            max_results=max_results,
            filter_source=filter_source,
            filter_doc_type=filter_doc_type,
        )
        self._fire("after_search", outcome)
        return outcome
