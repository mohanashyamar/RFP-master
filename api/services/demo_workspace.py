"""Idempotent synthetic demo organization for trial visitors."""

from __future__ import annotations

from local_rag.branding import app_display_name

import threading
from pathlib import Path

from local_rag.logger import log
from local_rag.security.trial_access import demo_org_id, demo_project_id, trial_login_enabled

DEMO_ORG_DISPLAY_NAME = f"{app_display_name()} Demo"
DEMO_LIBRARY_DISPLAY_NAME = "Sample handbook"

_SAMPLE_DOCS: dict[str, str] = {
    "lumen-handbook.md": """# Lumen Sample Company handbook

This file is synthetic sample content for the {app_display_name()} demo. It is not a client document.

Lumen Sample Company builds a fictional desk lamp called the Lumen Arc.

Support hours are Monday to Friday, 09:00 to 17:00 UTC.
The support contact is support@lumen-sample.example.

The sample office is in Pune. Visitors should ask about support hours or the Lumen Arc warranty.
""",
    "lumen-product-guide.md": """# Lumen Arc product guide

This file is synthetic sample content for the {app_display_name()} demo. It is not a client document.

The Lumen Arc lamp has three brightness levels: low, medium, and high.
The warranty lasts 24 months from the purchase date.
Replacement shades are available in white and graphite.

To reset the lamp, hold the power button for 8 seconds.
""",
    "lumen-security-faq.md": """# Lumen Sample security FAQ

This file is synthetic sample content for the {app_display_name()} demo. It is not a client document.

Sample documents in this demo workspace are stored only for product evaluation.
The demo does not contain customer proposals, contracts, or personal records.

A cited answer should point back to one of these sample files.
""",
}

_seed_lock = threading.Lock()
_seed_error: str | None = None
_seed_ready = False


def demo_workspace_ready() -> bool:
    return _seed_ready


def demo_workspace_error() -> str | None:
    return _seed_error


def schedule_demo_workspace_seed() -> None:
    if not trial_login_enabled():
        return
    thread = threading.Thread(
        target=_seed_in_background,
        name="trial-demo-seed",
        daemon=True,
    )
    thread.start()


def ensure_demo_workspace() -> None:
    """Create the demo org, library, and indexed sample documents if needed."""
    global _seed_error, _seed_ready
    with _seed_lock:
        try:
            _ensure_demo_workspace_locked()
        except Exception as exc:
            _seed_ready = False
            _seed_error = "The demo workspace could not be prepared."
            log.warning("[trial] Demo workspace seed failed: %s", exc)
            raise
        _seed_error = None
        _seed_ready = True


def _seed_in_background() -> None:
    try:
        ensure_demo_workspace()
    except Exception:
        log.warning("[trial] Background demo seed did not finish")


def _ensure_demo_workspace_locked() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.project.loader import load_manifest
    from local_rag.workspace.loader import load_workspace
    from local_rag.workspace.org import create_organization
    from local_rag.workspace.operations import add_node

    if not is_postgres_store_enabled():
        raise RuntimeError("Trial login requires PROJECT_STORE=postgres and DATABASE_URL.")

    org_id = demo_org_id()
    project_id = demo_project_id()
    workspace = _load_workspace_or_none()
    if workspace is None or workspace.organization_by_id(org_id) is None:
        create_organization(
            display_name=DEMO_ORG_DISPLAY_NAME,
            org_id=org_id,
        )
        workspace = load_workspace()

    root = workspace.org_root(org_id)
    if root is None:
        raise RuntimeError("Demo organization is missing its structure root.")

    library = next(
        (node for node in workspace.nodes if node.project_id == project_id),
        None,
    )
    if library is None:
        add_node(
            node_type="collection",
            display_name=DEMO_LIBRARY_DISPLAY_NAME,
            parent_id=root.id,
            project_id=project_id,
            embedding_model="BAAI/bge-small-en-v1.5",
        )

    manifest = load_manifest(project_id)
    if manifest is None:
        raise RuntimeError("Demo library manifest was not created.")

    _write_sample_documents(project_id)
    fingerprint = manifest.index_fingerprint if isinstance(manifest.index_fingerprint, dict) else {}
    if int(fingerprint.get("chunk_count") or 0) > 0 and _sample_documents_present(project_id):
        log.info("[trial] Demo workspace already indexed org_id=%s", org_id)
        return
    _index_sample_documents(org_id, project_id)
    refreshed = load_manifest(project_id)
    fingerprint = refreshed.index_fingerprint if refreshed and isinstance(refreshed.index_fingerprint, dict) else {}
    if int(fingerprint.get("chunk_count") or 0) <= 0:
        raise RuntimeError("Demo library indexing did not finish.")
    log.info("[trial] Demo workspace ready org_id=%s project_id=%s", org_id, project_id)


def _load_workspace_or_none():
    from local_rag.workspace.loader import load_workspace, workspace_path

    if not workspace_path().is_file():
        return None
    return load_workspace()


def _write_sample_documents(project_id: str) -> None:
    from local_rag.project.context import project_uploads_dir

    uploads = project_uploads_dir(project_id)
    uploads.mkdir(parents=True, exist_ok=True)
    for name, body in _SAMPLE_DOCS.items():
        path = uploads / name
        if not path.is_file():
            path.write_text(body.replace("{app_display_name()}", app_display_name()), encoding="utf-8")


def _sample_documents_present(project_id: str) -> bool:
    from local_rag.project.context import project_uploads_dir

    uploads = project_uploads_dir(project_id)
    return all((uploads / name).is_file() for name in _SAMPLE_DOCS)


def _index_sample_documents(org_id: str, project_id: str) -> None:
    from local_rag.ingest.connectors.local_folder import LocalFolderConnector
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.project.context import (
        get_active_project_id,
        project_uploads_dir,
        set_active_project_id,
    )
    from local_rag.project.loader import load_manifest
    from local_rag.project_scope import project_runtime_scope

    manifest = load_manifest(project_id)
    if manifest is None:
        raise RuntimeError("Demo library manifest was not created.")
    from local_rag.org.runtime import manifest_with_resolved_index

    manifest = manifest_with_resolved_index(manifest, org_id)
    uploads = project_uploads_dir(project_id)
    staging = uploads.parent / "trial-staging"
    previous_project = get_active_project_id()
    token = set_active_org_id(org_id)
    set_active_project_id(project_id)
    try:
        from local_rag.core.context_builder import RAGContextBuilder
        from local_rag.ingest.pipeline import IngestPipeline
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        snapshot = RuntimeSnapshot.from_manifest(manifest)
        context = RAGContextBuilder.from_config(
            RAGContextBuilder.config_from_snapshot(snapshot),
            manifest=manifest.to_dict() if hasattr(manifest, "to_dict") else None,
        )
        with project_runtime_scope(manifest, snapshot):
            result = LocalFolderConnector().run_ingest(
                uploads,
                staging,
                clean_first=False,
                cleanup_staging=True,
                pipeline=IngestPipeline.from_context(context),
            )
    finally:
        set_active_project_id(previous_project)
        reset_active_org_id(token)
    if result is None:
        raise RuntimeError("Demo sample documents were not indexed.")
    chunk_count = int(getattr(result, "added", 0) or 0) + int(getattr(result, "unchanged", 0) or 0)
    if chunk_count <= 0:
        raise RuntimeError("Demo sample documents were not indexed.")
    from local_rag.project.loader import load_manifest, record_ingest_complete

    manifest = load_manifest(project_id)
    if manifest is None:
        raise RuntimeError("Demo library manifest was not created.")
    record_ingest_complete(manifest, chunk_count=chunk_count)
