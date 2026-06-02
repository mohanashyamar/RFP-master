"""Org structure completeness gates for query and ingest."""

from __future__ import annotations

from local_rag.workspace.loader import load_workspace
from local_rag.workspace.structure_floating import unplaced_count

WORKSPACE_STRUCTURE_INCOMPLETE = "WORKSPACE_STRUCTURE_INCOMPLETE"


def org_structure_incomplete_message(org_id: str) -> str | None:
    count = unplaced_count(load_workspace(), org_id=org_id)
    if count == 0:
        return None
    noun = "node" if count == 1 else "nodes"
    return (
        f"{count} structure {noun} must be placed in the hierarchy before "
        "organization query or ingest. Open the structure canvas to connect them."
    )


def assert_org_structure_complete(org_id: str) -> None:
    message = org_structure_incomplete_message(org_id)
    if message:
        raise ValueError(message)
