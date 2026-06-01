"""Validate workspace collections use per-project org vector storage."""

from __future__ import annotations

from local_rag.org.vector_storage import org_storage_consistency, vector_storage_report
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.org import project_ids_for_org


def workspace_org_storage_errors() -> list[str]:
    """Return human-readable errors when any linked collection is not per-project org storage."""
    errors: list[str] = []
    try:
        manifest = load_workspace(create_if_missing=False)
    except FileNotFoundError:
        return errors
    for org in manifest.organizations:
        oid = org.id
        for pid in project_ids_for_org(oid):
            report = vector_storage_report(pid, org_id=oid)
            if report.mode == "unlinked":
                errors.append(
                    f"Collection {pid!r} is not linked to organization {oid!r}.",
                )
            elif report.mode != "per_project":
                errors.append(
                    f"Organization {oid!r} collection {pid!r} uses storage mode "
                    f"{report.mode!r} (expected per_project).",
                )
    return errors
