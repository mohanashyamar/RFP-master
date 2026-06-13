"""public_urls model-server registry (no legacy BGE/Jina-only keys)."""

from __future__ import annotations

from local_rag.models.routing import list_known_server_ids
from local_rag.runtime.public_urls import (
    backend_service_urls,
    build_dev_stack_payload,
    model_servers_from_backend,
    model_server_urls,
)


def test_backend_service_urls_only_registry_model_servers() -> None:
    backend = backend_service_urls()
    assert "model_server_bge_url" not in backend
    assert "model_server_jina_url" not in backend
    servers = model_servers_from_backend(backend)
    assert servers == model_server_urls()
    for server_id in list_known_server_ids():
        assert server_id in servers


def test_build_dev_stack_worker_backend_model_servers() -> None:
    payload = build_dev_stack_payload()
    worker = payload["worker_backend"]
    assert "model_servers" in worker
    assert isinstance(worker["model_servers"], dict)
    assert set(worker["model_servers"].keys()) == set(list_known_server_ids())
