"""Org-scoped knowledge base status (per-project collections)."""

from __future__ import annotations

from local_rag import config, vectorstore
from local_rag.index.types import KBStatus
from local_rag.org.storage import org_vector_db_path, project_collection_name
from local_rag.project.loader import load_manifest
from local_rag.org.runtime import manifest_with_resolved_index
from local_rag.runtime_config.snapshot import RuntimeSnapshot, runtime_snapshot_context
from local_rag.runtime_config.state import request_manifest_context
from local_rag.workspace.org import project_ids_for_org


def read_org_kb_status(org_id: str) -> KBStatus:
    """Return aggregated KB health for one organization."""
    project_ids = project_ids_for_org(org_id)
    if not project_ids:
        return KBStatus(
            ready=False,
            chunk_count=0,
            source_files=[],
            embedding_model="",
            db_path=str(org_vector_db_path(org_id)),
            collection_name="(no collections)",
            message="Organization has no collections.",
        )
    total_chunks = 0
    all_sources: list[str] = []
    ready = False
    embedding_model = ""
    for project_id in project_ids:
        manifest = load_manifest(project_id)
        if manifest is None:
            continue
        manifest = manifest_with_resolved_index(manifest, org_id)
        snapshot = RuntimeSnapshot.from_manifest(manifest)
        with request_manifest_context(manifest), runtime_snapshot_context(snapshot):
            vectorstore.sync_vectorstore_if_kb_rebuilt_externally()
            if not vectorstore.is_ready():
                vectorstore.load()
            status = vectorstore.status()
            total_chunks += status.chunk_count or 0
            all_sources.extend(status.source_files or [])
            if status.ready:
                ready = True
            if status.embedding_model:
                embedding_model = status.embedding_model
    coll_label = (
        f"(per-project, {len(project_ids)} collections)"
        if len(project_ids) != 1
        else project_collection_name(project_ids[0])
    )
    return KBStatus(
        ready=ready,
        chunk_count=total_chunks,
        source_files=sorted(set(all_sources)),
        embedding_model=embedding_model or config.EMBEDDING_MODEL,
        db_path=str(org_vector_db_path(org_id)),
        collection_name=coll_label,
    )
