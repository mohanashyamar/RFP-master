"""Org-scoped knowledge base status (correct snapshot binding)."""

from __future__ import annotations

from local_rag import vectorstore
from local_rag.index.types import KBStatus
from local_rag.org.runtime import build_org_snapshot
from local_rag.org.storage import org_collection_name, org_vector_db_path
from local_rag.project_scope import project_runtime_scope
from local_rag.workspace.org import project_ids_for_org


def read_org_kb_status(org_id: str) -> KBStatus:
    """
    Return KB health for one organization.

    Must run under the org runtime snapshot — not the MCP/API default preload store.
    """
    project_ids = project_ids_for_org(org_id)
    if not project_ids:
        return KBStatus(
            ready=False,
            chunk_count=0,
            source_files=[],
            embedding_model="",
            db_path=str(org_vector_db_path(org_id)),
            collection_name=org_collection_name(org_id),
            message="Organization has no collections.",
        )
    snapshot, ref_manifest = build_org_snapshot(org_id, project_ids)
    with project_runtime_scope(ref_manifest, snapshot):
        vectorstore.sync_vectorstore_if_kb_rebuilt_externally()
        if not vectorstore.is_ready():
            vectorstore.load()
        return vectorstore.status()
