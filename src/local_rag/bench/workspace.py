"""Create an isolated benchmark project that uses the real ingest/retrieval path."""

from __future__ import annotations

import os
from pathlib import Path

from local_rag.bench.dataset import RetrievalDataset, write_corpus_files
from local_rag.bench.fetch import EMBEDDING_MODEL, RERANKER_MODEL
from local_rag.project.loader import apply_project, save_manifest
from local_rag.project.manifest import new_project_manifest


PROJECT_ID = "retrieval-bench"
ORG_ID = "bench-org"


def configure_offline_runtime() -> None:
    os.environ.setdefault("ALLOW_MODEL_AUTO_DOWNLOAD", "false")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("SMARTD_DEPLOY_PROFILE", "dev-docker")
    os.environ.setdefault("PROJECT_STORE", "yaml")
    os.environ.setdefault("ACTIVE_VECTOR_BACKEND", "chroma")
    os.environ.setdefault("QUERY_CACHE_MODE", "off")
    os.environ.setdefault("QUERY_ROUTING_MODE", "off")
    os.environ.setdefault("MULTI_HOP_MODE", "off")
    os.environ.setdefault("RESCUE_MODE", "off")
    os.environ.setdefault("QUERY_VARIANT_MODE", "minimal")
    os.environ.setdefault("RETRIEVAL_CONFIDENCE_THRESHOLD", "0.01")
    os.environ.setdefault("EMBEDDING_MODEL", EMBEDDING_MODEL)
    os.environ.setdefault("RERANKER_MODEL", RERANKER_MODEL)
    os.environ.setdefault("RERANK_HTTP_TIMEOUT_SECONDS", "180")
    from local_rag.runtime.model_download_guard import enforce_model_download_policy
    from local_rag.security.request_principal import RequestPrincipal, bind_request_principal

    enforce_model_download_policy()
    # Public IR corpora have no document ACL. Bind a platform admin so the
    # retrieval path does not 4x-overfetch candidates for a missing principal.
    bind_request_principal(RequestPrincipal(user_id="bench", is_platform_admin=True))


def _link_project_under_org() -> None:
    from local_rag.workspace.loader import clear_workspace_cache
    from local_rag.workspace.operations import add_node
    from local_rag.workspace.org import create_organization
    from local_rag.workspace.schema import NODE_COLLECTION, NODE_DIVISION, NODE_TEAM

    clear_workspace_cache()
    _manifest, _record, root = create_organization(
        display_name="Benchmark Org",
        org_id=ORG_ID,
    )
    _ws, division = add_node(node_type=NODE_DIVISION, display_name="Bench", parent_id=root.id)
    _ws, team = add_node(node_type=NODE_TEAM, display_name="Bench Team", parent_id=division.id)
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Retrieval Bench",
        parent_id=team.id,
        project_id=PROJECT_ID,
        embedding_model=EMBEDDING_MODEL,
        reranker_model=RERANKER_MODEL,
    )


def bind_project_root(work_root: Path) -> None:
    """Point this process at the isolated bench workspace.

    ``local_rag.config.PROJECT_ROOT`` is resolved from the install path at import
    time, while relative BM25/index paths are joined against that constant.
    """
    root = work_root.resolve()
    os.environ["PROJECT_ROOT"] = str(root)
    import local_rag.config as config

    config.PROJECT_ROOT = root


def prepare_workspace(work_root: Path, dataset: RetrievalDataset) -> tuple[Path, list[Path]]:
    work_root.mkdir(parents=True, exist_ok=True)
    bind_project_root(work_root)
    from local_rag.runtime_config.resolver import reload_runtime_config
    from local_rag.org.context import set_active_org_id

    reload_runtime_config()
    corpus_dir = work_root / "projects" / PROJECT_ID / "uploads"
    files = write_corpus_files(dataset, corpus_dir)
    _link_project_under_org()
    set_active_org_id(ORG_ID)
    manifest = new_project_manifest(
        PROJECT_ID,
        display_name="Retrieval benchmark",
        embedding_model=EMBEDDING_MODEL,
        reranker_model=RERANKER_MODEL,
        org_id=ORG_ID,
    )
    manifest.index["backend"] = "chroma"
    manifest.retrieval = {
        "mode": "hybrid",
        "variant_mode": "minimal",
        "query_routing": "off",
        "multi_hop": "off",
        "query_cache": "off",
        "rescue": "off",
        "confidence_threshold": 0.01,
        "rerank": {"provider": "local", "model": RERANKER_MODEL},
    }
    save_manifest(manifest)
    issues = apply_project(manifest, force_reindex=True)
    blocking = [issue for issue in issues if getattr(issue, "severity", "") == "block"]
    if blocking:
        messages = "; ".join(getattr(issue, "message", str(issue)) for issue in blocking[:5])
        raise RuntimeError(f"Benchmark project manifest invalid: {messages}")
    (work_root / "projects" / ".active_project").write_text(PROJECT_ID, encoding="utf-8")
    set_active_org_id(ORG_ID)
    return corpus_dir, files
