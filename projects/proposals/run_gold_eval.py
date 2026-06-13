"""Run retrieval gold eval under project runtime scope (Docker-friendly)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("PROJECT_STORE", "postgres")

from local_rag.core.context import RAGContext
from local_rag.eval.run_retrieval_eval import run_eval
from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.loader import load_manifest
from local_rag.project_scope import project_runtime_scope
from local_rag.runtime_config.snapshot import RuntimeSnapshot


def main() -> int:
    project_id = "proposals"
    gold = Path(__file__).resolve().parent / "retrieval_gold.jsonl"
    manifest = load_manifest(project_id)
    if manifest is None:
        print(f"Project not found: {project_id}", file=sys.stderr)
        return 2
    org_id, _ = resolve_project_org_context(project_id)
    token = set_active_org_id(org_id) if org_id else None
    try:
        snapshot = RuntimeSnapshot.from_manifest(manifest)
        manifest_dict = manifest.to_dict()
        ctx = RAGContext.for_snapshot(snapshot, manifest_dict)
        with project_runtime_scope(manifest, snapshot):
            from local_rag.core.config_builder import activate_context_config
            from local_rag import vectorstore

            activate_context_config(ctx)
            vectorstore._binding = None
            if not vectorstore.load() or not vectorstore.is_ready():
                print("Vector store not ready", file=sys.stderr)
                return 2
            status = vectorstore.status()
            print(f"chunks={status.chunk_count} collection={ctx.config.active_collection_name()}")
            return run_eval(gold_path=gold, top_k=5, min_recall=1.0)
    finally:
        if token is not None:
            reset_active_org_id(token)


if __name__ == "__main__":
    raise SystemExit(main())
