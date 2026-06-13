import os, sys
from pathlib import Path
os.environ.setdefault("PROJECT_STORE", "postgres")
from local_rag.core.context import RAGContext
from local_rag.eval.run_retrieval_eval import run_eval
from local_rag.org.context import reset_active_org_id, set_active_org_id
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.loader import load_manifest
from local_rag.project_scope import project_runtime_scope
from local_rag.runtime_config.snapshot import RuntimeSnapshot

project_id = "proposals"
gold = Path("projects/proposals/retrieval_gold.jsonl")
manifest = load_manifest(project_id)
org_id, _ = resolve_project_org_context(project_id)
token = set_active_org_id(org_id) if org_id else None
try:
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    ctx = RAGContext.for_snapshot(snapshot, manifest.to_dict())
    with project_runtime_scope(manifest, snapshot):
        from local_rag.core.config_builder import activate_context_config
        from local_rag import vectorstore
        activate_context_config(ctx)
        vectorstore._binding = None
        vectorstore.load()
        st = vectorstore.status()
        print(f"chunks={st.chunk_count} collection={ctx.config.active_collection_name()}")
        rc = run_eval(gold_path=gold, top_k=5, min_recall=1.0)
        print("EVAL_EXIT", rc)
        sys.exit(rc)
finally:
    if token: reset_active_org_id(token)
