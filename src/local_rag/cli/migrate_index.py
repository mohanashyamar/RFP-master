"""CLI: migrate dense index between backends and re-embedding promotion."""

from __future__ import annotations

import json

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command("report")
def report_cmd(
    source_backend: str = typer.Argument("chroma", help="Source backend: chroma | pgvector | qdrant"),
) -> None:
    """Report migration readiness for the active project index binding."""
    from local_rag.index.registry import get_index_backend, resolve_backend_name
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    index = getattr(manifest, "index", None) if manifest is not None else None
    active = resolve_backend_name(index if isinstance(index, dict) else None)
    backend = get_index_backend(index if isinstance(index, dict) else None)
    payload = {
        "active_backend": active,
        "source_backend": source_backend.lower(),
        "ready": backend.is_ready(),
        "chunk_count": backend.status().chunk_count if backend.is_ready() else 0,
        "note": "Full cross-backend copy is not automated yet; use ingest rebuild after switching manifest backend.",
    }
    typer.echo(json.dumps(payload, indent=2))


@app.command("reembed-prepare")
def reembed_prepare_cmd() -> None:
    """Create an empty Chroma shadow collection named ``{active}_v2`` for re-embedding."""
    from local_rag.ingest.chroma_persist import _collection_metadata
    from local_rag.ingest.reembed_migration import prepare_shadow_collection, shadow_collection_name
    from local_rag.runtime.bootstrap import bootstrap_runtime
    from local_rag.runtime_config.access import active_rag_config
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    bootstrap_runtime(apply_active_project=True)
    cfg = active_rag_config()
    client = open_chroma_for_index(tenant=cfg.active_tenant(), database=cfg.active_database())
    from local_rag.index.embedding_functions import get_selected_embedding_model
    from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction
    from local_rag.providers.factory import build_embedding_provider_for_model

    model_id = get_selected_embedding_model()
    embedding_fn = ProviderBackedEmbeddingFunction(
        model_id,
        build_embedding_provider_for_model(model_id),
        is_query=False,
    )
    shadow = prepare_shadow_collection(
        client,
        collection_name=cfg.active_collection_name(),
        embedding_fn=embedding_fn,
        metadata=_collection_metadata(),
    )
    typer.echo(json.dumps({"shadow_collection": shadow, "promote_target": cfg.active_collection_name()}))


@app.command("reembed-promote")
def reembed_promote_cmd() -> None:
    """Promote ``{active}_v2`` shadow collection to the active collection."""
    from local_rag.ingest.chroma_persist import _collection_metadata
    from local_rag.ingest.reembed_migration import promote_shadow_collection, shadow_collection_name
    from local_rag.runtime.bootstrap import bootstrap_runtime
    from local_rag.runtime_config.access import active_rag_config
    from local_rag.vectorstore.chroma_client import open_chroma_for_index

    bootstrap_runtime(apply_active_project=True)
    cfg = active_rag_config()
    client = open_chroma_for_index(tenant=cfg.active_tenant(), database=cfg.active_database())
    from local_rag.index.embedding_functions import get_selected_embedding_model
    from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction
    from local_rag.providers.factory import build_embedding_provider_for_model

    model_id = get_selected_embedding_model()
    embedding_fn = ProviderBackedEmbeddingFunction(
        model_id,
        build_embedding_provider_for_model(model_id),
        is_query=False,
    )
    state = promote_shadow_collection(
        client,
        collection_name=cfg.active_collection_name(),
        embedding_fn=embedding_fn,
        metadata=_collection_metadata(),
    )
    typer.echo(json.dumps({
        "active_collection": state.active_collection,
        "shadow_collection": shadow_collection_name(state.active_collection),
        "chunk_count": state.shadow_count,
    }))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
