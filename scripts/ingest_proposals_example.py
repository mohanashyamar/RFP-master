from pathlib import Path
from api.ingest_runtime import _run_pipeline_sync
from local_rag.org.context import set_active_org_id
from local_rag.org.storage import resolve_project_org_context

project_id = "proposals"
org_id, _ = resolve_project_org_context(project_id)
token = set_active_org_id(org_id) if org_id else None
staged = [str(Path("projects/proposals/uploads/rfp-security-gold.xlsx").resolve())]
try:
    result = _run_pipeline_sync(
        project_id=project_id,
        staged_paths=staged,
        clean_first=True,
        formats=None,
    )
    print("INGEST", result)
finally:
    if token:
        from local_rag.org.context import reset_active_org_id
        reset_active_org_id(token)
