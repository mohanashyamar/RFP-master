"""Load, save, and apply KB project manifests."""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
from pathlib import Path
from typing import Any

from dotenv import set_key

from local_rag.compatibility import apply_stack_to_manifest_slice, validate_project
from local_rag.runtime_config.access import active_rag_config
from local_rag.runtime_config.paths import active_project_root
from local_rag.compatibility.types import CompatibilityIssue
from local_rag.settings_schema import BUILTIN_DEFAULTS
from local_rag.project.manifest import (
    ProjectManifest,
    new_project_manifest,
    update_index_fingerprint,
    validate_project_id,
)

def projects_root() -> Path:
    return active_project_root() / "projects"


MANIFEST_FILENAME = "kb.project.yaml"
ENV_FILENAME = ".env"

log = logging.getLogger(__name__)

_BUSY_ERRNOS = frozenset({16, 26})  # EBUSY, ETXTBSY — common on bind-mounted .env in Docker


def _set_env_key_tolerant(env_path: Path, key: str, value: str) -> None:
    """Update a .env file; skip disk write if the mount is busy (runtime already updated)."""
    try:
        set_key(str(env_path), key, value)
    except OSError as exc:
        if getattr(exc, "errno", None) not in _BUSY_ERRNOS:
            raise
        log.warning(
            "Skipped persisting %s to %s (%s); in-process env was updated.",
            key,
            env_path,
            exc,
        )

_apply_lock = threading.Lock()
_manifest_cache: dict[str, ProjectManifest] = {}
_manifest_cache_lock = threading.Lock()


def project_dir(project_id: str) -> Path:
    validate_project_id(project_id)
    return projects_root() / project_id


def manifest_path(project_id: str) -> Path:
    return project_dir(project_id) / MANIFEST_FILENAME


def _manifest_to_text(manifest: ProjectManifest) -> str:
    from local_rag.project.io import dumps_manifest
    return dumps_manifest(manifest.to_dict())


def _manifest_from_text(text: str) -> ProjectManifest:
    from local_rag.project.io import loads_manifest
    return ProjectManifest.from_dict(loads_manifest(text))


def save_manifest(manifest: ProjectManifest) -> Path:
    import os

    if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
        from local_rag.project.store import resolve_project_store

        store = resolve_project_store()
        try:
            store.save(manifest)
        except Exception as exc:
            from local_rag.db.errors import ConcurrentUpdateError

            if isinstance(exc, ConcurrentUpdateError):
                raise ValueError(str(exc)) from exc
            raise
        with _manifest_cache_lock:
            _manifest_cache[manifest.project_id] = manifest
        return manifest_path(manifest.project_id)
    path = manifest_path(manifest.project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_manifest_to_text(manifest), encoding="utf-8")
    with _manifest_cache_lock:
        _manifest_cache[manifest.project_id] = manifest
    return path


def load_manifest(project_id: str) -> ProjectManifest | None:
    import os

    if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
        from local_rag.project.store import resolve_project_store

        return resolve_project_store().load(project_id)
    path = manifest_path(project_id)
    if not path.is_file():
        with _manifest_cache_lock:
            _manifest_cache.pop(project_id, None)
        return None
    with _manifest_cache_lock:
        cached = _manifest_cache.get(project_id)
    if cached is not None:
        return cached
    manifest = _manifest_from_text(path.read_text(encoding="utf-8"))
    with _manifest_cache_lock:
        _manifest_cache[project_id] = manifest
    return manifest


def clear_manifest_cache(project_id: str | None = None) -> None:
    with _manifest_cache_lock:
        if project_id is None:
            _manifest_cache.clear()
        else:
            _manifest_cache.pop(project_id, None)


def list_projects() -> list[str]:
    import os

    if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
        from local_rag.project.store import resolve_project_store

        return resolve_project_store().list_ids()
    from local_rag.project.manifest import is_valid_project_id

    if not projects_root().is_dir():
        return []
    out: list[str] = []
    for p in sorted(projects_root().iterdir(), key=lambda entry: entry.name):
        if not p.is_dir() or p.name == "_workspace":
            continue
        if not (p / MANIFEST_FILENAME).is_file():
            continue
        if not is_valid_project_id(p.name):
            log.warning("Skipping project directory with invalid project_id: %s", p.name)
            continue
        out.append(p.name)
    return out


def delete_project(project_id: str, *, hard: bool = True) -> None:
    """Remove project from disk and workspace tree if linked."""
    from local_rag.workspace.operations import delete_node, load_workspace
    from local_rag.workspace.schema import NODE_COLLECTION

    validate_project_id(project_id)
    ws = load_workspace()
    for node in ws.nodes:
        if node.type == NODE_COLLECTION and node.project_id == project_id:
            delete_node(node.id, cascade=True, hard_project=hard)
            return
    if hard:
        shutil.rmtree(project_dir(project_id), ignore_errors=True)


def _corpus_tags_json(manifest: ProjectManifest) -> str:
    from local_rag.ingest.corpus_tags import ALLOWED_CORPUS_TAG_KEYS

    raw = (manifest.corpus.get("tags") or {}) if isinstance(manifest.corpus, dict) else {}
    if not isinstance(raw, dict):
        return ""
    filtered: dict[str, str] = {}
    for key, value in raw.items():
        name = str(key).strip()
        if name not in ALLOWED_CORPUS_TAG_KEYS:
            continue
        text = str(value).strip()
        if text:
            filtered[name] = text
    if not filtered:
        return ""
    return json.dumps(filtered, separators=(",", ":"))


def _tabular_threshold_env_updates(tabular: dict) -> dict[str, str]:
    updates: dict[str, str] = {}
    for key, env_key in (
        ("matrix_threshold", "INGEST_TABULAR_MATRIX_THRESHOLD"),
        ("transposed_threshold", "INGEST_TABULAR_TRANSPOSED_THRESHOLD"),
        ("pivot_threshold", "INGEST_TABULAR_PIVOT_THRESHOLD"),
        ("min_shape_confidence", "INGEST_TABULAR_MIN_SHAPE_CONFIDENCE"),
    ):
        value = tabular.get(key)
        if value is not None:
            updates[env_key] = str(value)
    max_rows = tabular.get("group_summary_max_rows")
    if max_rows is not None:
        updates["INGEST_TABULAR_GROUP_SUMMARY_MAX_ROWS"] = str(int(max_rows))
    sheet_overrides = tabular.get("sheet_overrides")
    if isinstance(sheet_overrides, dict) and sheet_overrides:
        updates["INGEST_TABULAR_SHEET_OVERRIDES"] = json.dumps(sheet_overrides, separators=(",", ":"))
    file_overrides = tabular.get("file_overrides")
    if isinstance(file_overrides, dict) and file_overrides:
        updates["INGEST_TABULAR_FILE_OVERRIDES"] = json.dumps(file_overrides, separators=(",", ":"))
    flatten = tabular.get("excel_flatten_merges")
    if flatten is not None:
        updates["INGEST_EXCEL_FLATTEN_MERGES"] = "true" if bool(flatten) else "false"
    return updates


def _tabular_anchor_env_updates(tabular: dict) -> dict[str, str]:
    """Map ``chunking.tabular`` anchor settings to ingest env keys."""
    updates: dict[str, str] = {}
    anchor = tabular.get("anchor_column")
    if anchor is not None:
        name = str(anchor).strip()
        if name:
            updates["INGEST_ANCHOR_COLUMN"] = name
    idx = tabular.get("anchor_column_index")
    if idx is not None:
        try:
            updates["INGEST_ANCHOR_COLUMN_INDEX"] = str(int(idx))
        except (TypeError, ValueError):
            pass
    return updates


def _core_manifest_env_updates(manifest: ProjectManifest) -> dict[str, str]:
    from local_rag.org.storage import resolve_vector_index_for_project

    index = resolve_vector_index_for_project(manifest.project_id, manifest.index)
    embedding = manifest.embedding
    retrieval = manifest.retrieval
    rerank = retrieval.get("rerank") or {}
    prose = manifest.chunking.get("prose") or {}
    tabular = manifest.chunking.get("tabular") or {}
    ingest_cfg = manifest.ingest if isinstance(manifest.ingest, dict) else {}
    updates = {
        "COLLECTION_NAME": str(index.get("collection", "kb")),
        "VECTOR_DB_PATH": str(index.get("path", f"projects/{manifest.project_id}/vector_db")),
        "CHROMA_TENANT": str(index.get("tenant") or ""),
        "CHROMA_DATABASE": str(index.get("database") or ""),
        "BM25_PATH": str(index.get("bm25_path") or ""),
        "KNOWLEDGE_BASE_PATH": str(
            index.get("knowledge_base_path", f"projects/{manifest.project_id}/data")
        ),
        "EMBEDDING_MODEL": str(embedding.get("model", BUILTIN_DEFAULTS["EMBEDDING_MODEL"])),
        "EMBEDDING_QUERY_FAMILY": str(embedding.get("family", "bge")),
        "RERANKER_MODEL": str(rerank.get("model", BUILTIN_DEFAULTS["RERANKER_MODEL"])),
        "INGEST_CHUNK_SIZE_TOKENS": str(prose.get("chunk_tokens", 512)),
        "INGEST_CHUNK_OVERLAP_TOKENS": str(prose.get("overlap_tokens", 64)),
        "INGEST_MIN_CHUNK_CHARS": str(prose.get("min_chars", 40)),
        "INGEST_TABULAR_MIN_CHUNK_CHARS": str(tabular.get("min_chars", 20)),
        "QUERY_VARIANT_MODE": str(retrieval.get("variant_mode", "smart")),
        "INGEST_EXCEL_MARKDOWN_MODE": str(tabular.get("mode", "tabular")),
        "INGEST_ENRICH_METADATA": "true" if ingest_cfg.get("enrich_metadata") else "false",
        "INGEST_PDF_TABLE_MODE": str(ingest_cfg.get("pdf_table_mode", "auto")),
    }
    updates.update(_tabular_anchor_env_updates(tabular))
    updates.update(_tabular_threshold_env_updates(tabular))
    strategy = str(prose.get("strategy", "") or "").strip().lower()
    if strategy:
        updates["INGEST_CHUNKER_MODE"] = strategy
    return updates


def _generation_env_updates(generation: dict[str, Any]) -> dict[str, str]:
    updates: dict[str, str] = {}
    if generation.get("max_output_tokens") is not None:
        updates["LLM_MAX_OUTPUT_TOKENS"] = str(int(generation["max_output_tokens"]))
    gen_provider = str(generation.get("provider", "") or "").strip()
    if gen_provider:
        updates["LLM_PROVIDER"] = gen_provider
    gen_model = str(generation.get("model", "") or "").strip()
    if gen_model:
        updates["LLM_MODEL"] = gen_model
    if generation.get("temperature") is not None:
        updates["LLM_TEMPERATURE"] = str(float(generation["temperature"]))
    profile = str(generation.get("context_profile", "") or "").strip()
    if profile:
        updates["GENERATION_CONTEXT_PROFILE"] = profile
    return updates


def _warn_retrieval_preset_env_deprecated(profile: str) -> None:
    env_preset = os.environ.get("RETRIEVAL_PRESET", "").strip()
    if not env_preset:
        return
    log.warning(
        "RETRIEVAL_PRESET=%s in the environment is ignored when retrieval.profile=%s "
        "is set in kb.project.yaml; the manifest owns the model-stack preset.",
        env_preset,
        profile,
    )


def _retrieval_env_updates(retrieval: dict[str, Any]) -> dict[str, str]:
    updates: dict[str, str] = {}
    profile = str(retrieval.get("profile", "") or "").strip()
    if profile:
        from local_rag.core.config_registry.model_fields import retrieval_preset_for_profile
        from local_rag.retrieval.profile_tuning import retrieval_profile_env_updates

        preset = retrieval_preset_for_profile(profile)
        if preset:
            updates["RETRIEVAL_PRESET"] = preset
        updates.update(retrieval_profile_env_updates(profile))
    if retrieval.get("confidence_threshold") is not None:
        updates["RETRIEVAL_CONFIDENCE_THRESHOLD"] = str(float(retrieval["confidence_threshold"]))
    if retrieval.get("top_k") is not None:
        updates["RETRIEVAL_LOG_NO_MATCH_TOP_K"] = str(int(retrieval["top_k"]))
    if retrieval.get("multi_hop_max_subqueries") is not None:
        updates["MULTI_HOP_MAX_SUBQUERIES"] = str(int(retrieval["multi_hop_max_subqueries"]))
    adaptive = retrieval.get("adaptive")
    if isinstance(adaptive, dict):
        routing = str(adaptive.get("query_routing", "") or "").strip().lower()
        if routing:
            updates["QUERY_ROUTING_MODE"] = routing
        multi_hop = str(adaptive.get("multi_hop", "") or "").strip().lower()
        if multi_hop:
            updates["MULTI_HOP_MODE"] = multi_hop
        query_cache = str(adaptive.get("query_cache", "") or "").strip().lower()
        if query_cache:
            updates["QUERY_CACHE_MODE"] = query_cache
        rescue = str(adaptive.get("rescue", "") or "").strip().lower()
        if rescue:
            updates["RESCUE_MODE"] = rescue
        no_match_forensics = str(adaptive.get("no_match_forensics", "") or "").strip().lower()
        if no_match_forensics:
            updates["NO_MATCH_FORENSICS_MODE"] = no_match_forensics
    return updates


def _security_env_updates(security: dict[str, Any]) -> dict[str, str]:
    updates: dict[str, str] = {}
    adaptive = security.get("adaptive")
    if isinstance(adaptive, dict):
        retrieval_audit = str(adaptive.get("retrieval_audit", "") or "").strip().lower()
        if retrieval_audit:
            updates["RETRIEVAL_AUDIT_MODE"] = retrieval_audit
    return updates


def _ingest_env_updates(ingest: dict[str, Any]) -> dict[str, str]:
    updates: dict[str, str] = {}
    adaptive = ingest.get("adaptive")
    if isinstance(adaptive, dict):
        queue = str(adaptive.get("queue", "") or "").strip().lower()
        if queue:
            updates["INGEST_QUEUE_MODE"] = queue
    return updates


def manifest_to_env_updates(manifest: ProjectManifest) -> dict[str, str]:
    """Map manifest fields to runtime .env keys."""
    updates = _core_manifest_env_updates(manifest)
    generation = manifest.generation if isinstance(manifest.generation, dict) else {}
    updates.update(_generation_env_updates(generation))
    tags_json = _corpus_tags_json(manifest)
    if tags_json:
        updates["INGEST_CORPUS_TAGS"] = tags_json
    updates.update(_retrieval_env_updates(manifest.retrieval))
    security = manifest.security if isinstance(manifest.security, dict) else {}
    updates.update(_security_env_updates(security))
    ingest = manifest.ingest if isinstance(manifest.ingest, dict) else {}
    updates.update(_ingest_env_updates(ingest))
    return updates


def write_project_env(manifest: ProjectManifest) -> Path:
    env_path = project_dir(manifest.project_id) / ENV_FILENAME
    env_path.parent.mkdir(parents=True, exist_ok=True)
    if not env_path.is_file():
        env_path.write_text("# Generated by RAG Studio\n", encoding="utf-8")
    for key, value in manifest_to_env_updates(manifest).items():
        _set_env_key_tolerant(env_path, key, value)
    return env_path


_INDEX_CONFLICT_CODES = frozenset({"DIMENSION_MISMATCH", "REINGEST_REQUIRED", "STACK_SWITCH"})


def apply_project(
    manifest: ProjectManifest,
    *,
    sync_process_runtime: bool = True,
) -> list[CompatibilityIssue]:
    """
    Persist manifest, write project .env, optionally sync process runtime and root .env.

    Index-incompatibility (dimension, chunk, stack) is reported in returned issues;
    the vector store is not auto-wiped. Re-index remains an explicit user action.
    Config errors and MODEL_LOCKED remain hard blocks.
    """
    issues = validate_project(manifest.to_dict())
    blocking = [i for i in issues if i.severity == "block"]
    hard_blocks = [i for i in blocking if i.code not in _INDEX_CONFLICT_CODES]
    if hard_blocks:
        return list(blocking)

    with _apply_lock:
        save_manifest(manifest)
        write_project_env(manifest)
        data_dir = project_dir(manifest.project_id) / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        vector_dir = active_project_root() / str(manifest.index.get("path", ""))
        vector_dir.mkdir(parents=True, exist_ok=True)
        if sync_process_runtime:
            from local_rag import config as _cfg
            from local_rag.runtime_config.keys import ROOT_ENV_ON_APPLY_KEYS
            from local_rag.runtime_config.state import request_manifest_context
            from local_rag.logging_config import attach_project_file_handler
            from local_rag.project.context import set_active_project_id

            attach_project_file_handler(manifest.project_id)
            retrieval = manifest.retrieval if isinstance(manifest.retrieval, dict) else {}
            profile = str(retrieval.get("profile", "") or "").strip()
            if profile:
                _warn_retrieval_preset_env_deprecated(profile)
            updates = manifest_to_env_updates(manifest)
            os.environ.update(updates)
            with request_manifest_context(manifest):
                _cfg.reload_runtime_config()
            root_env = active_project_root() / ".env"
            if not root_env.is_file():
                root_env.write_text(
                    "# Root .env — IT secrets/infra only; per-KB behavior in kb.project.yaml\n",
                    encoding="utf-8",
                )
            for key, value in updates.items():
                if key in ROOT_ENV_ON_APPLY_KEYS:
                    _set_env_key_tolerant(root_env, key, value)
            set_active_project_id(manifest.project_id)
            from local_rag.core.active_context import clear_active_context

            clear_active_context()

    return list(issues)


def set_search_stack(manifest: ProjectManifest, stack_id: str) -> ProjectManifest:
    manifest.merge_stack_slice(apply_stack_to_manifest_slice(stack_id))
    return manifest


def export_to_app(manifest: ProjectManifest, app_name: str | None = None) -> Path:
    """Scaffold apps/<name>/ from templates/app."""
    from local_rag.project.app_scaffold import (
        assert_scaffold_fully_substituted,
        normalize_app_id,
        substitute_app_placeholders,
    )

    name = app_name or manifest.project_id
    validate_project_id(name.replace("_", "-") if "_" in name else name)
    safe_name = normalize_app_id(name)
    dest = active_project_root() / "apps" / safe_name
    template = active_project_root() / "templates" / "app"
    if dest.exists():
        raise FileExistsError(f"App directory already exists: {dest}")
    shutil.copytree(template, dest)
    substitute_app_placeholders(dest, safe_name)
    assert_scaffold_fully_substituted(dest)
    apply_project(manifest, sync_process_runtime=False)
    project_env = write_project_env(manifest)
    target_env = dest / ".env"
    shutil.copy(project_env, target_env)
    save_manifest(manifest)
    return dest


def record_ingest_complete(manifest: ProjectManifest, chunk_count: int) -> None:
    update_index_fingerprint(manifest, chunk_count=chunk_count)
    if os.environ.get("RAG_LOCK_MODELS_AFTER_INGEST", "").lower() == "true":
        manifest.model_locked = True
    save_manifest(manifest)


def duplicate_project(source_id: str, new_id: str, *, display_name: str | None = None) -> ProjectManifest:
    """Clone manifest and paths; does not copy vector data."""
    validate_project_id(new_id)
    source = load_manifest(source_id)
    if source is None:
        raise FileNotFoundError(f"Project not found: {source_id}")
    if load_manifest(new_id) is not None:
        raise FileExistsError(f"Project already exists: {new_id}")
    data = source.to_dict()
    data["project_id"] = new_id
    data["display_name"] = display_name or f"{source.display_name} (copy)"
    data["index"] = {
        "backend": "chroma",
        "path": f"projects/{new_id}/vector_db",
        "collection": f"{new_id.replace('-', '_')}_kb",
        "knowledge_base_path": f"projects/{new_id}/data",
    }
    data["index_fingerprint"] = None
    manifest = ProjectManifest.from_dict(data)
    save_manifest(manifest)
    write_project_env(manifest)
    project_dir(new_id).mkdir(parents=True, exist_ok=True)
    (project_dir(new_id) / "data").mkdir(exist_ok=True)
    (project_dir(new_id) / "uploads").mkdir(exist_ok=True)
    from local_rag.workspace.loader import load_workspace
    from local_rag.workspace.operations import register_existing_collection_node

    from local_rag.workspace.schema import NODE_ORGANIZATION

    ws = load_workspace()
    source_parent: str | None = None
    source_type = "collection"
    for node in ws.nodes:
        if ws.is_library_node(node) and node.project_id == source_id:
            source_parent = node.parent_id
            source_type = node.type
            break
    if source_parent is None:
        org_roots = [n for n in ws.nodes if n.parent_id is None and n.type == NODE_ORGANIZATION]
        if org_roots:
            source_parent = org_roots[0].id
    register_existing_collection_node(
        project_id=new_id,
        display_name=manifest.display_name,
        parent_id=source_parent,
        node_type=source_type,
    )
    return manifest


def finalize_ingest_for_project(project_id: str) -> None:
    """Update project fingerprint after ingest under that project's runtime scope."""
    manifest = load_manifest(project_id)
    if manifest is None:
        return
    from local_rag import vectorstore
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    snapshot = RuntimeSnapshot.from_manifest(manifest)
    with project_runtime_scope(manifest, snapshot):
        count = vectorstore.status().chunk_count if vectorstore.is_ready() else 0
    record_ingest_complete(manifest, chunk_count=count)


def finalize_ingest_for_active_project() -> None:
    """Update active project fingerprint after successful ingest."""
    from local_rag.project.context import get_active_project_id
    pid = get_active_project_id()
    if not pid:
        return
    finalize_ingest_for_project(pid)
