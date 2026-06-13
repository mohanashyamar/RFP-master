"""Model listings for RAG Builder — offline catalog + optional live provider fetch."""

from __future__ import annotations

from typing import Any

from local_rag.compatibility.catalog import load_catalog
from local_rag.design.credentials import get_credential_secret
from local_rag.models.routing import catalog_server_for_model
from local_rag.models.server_probe import model_availability_on_server


_OFFLINE_CHAT_MODELS: list[dict[str, Any]] = [
    {"id": "gpt-4o", "role": "chat", "source": "offline_catalog", "label": "GPT-4o"},
    {"id": "gpt-4o-mini", "role": "chat", "source": "offline_catalog", "label": "GPT-4o mini"},
    {"id": "claude-3-5-sonnet-20241022", "role": "chat", "source": "offline_catalog", "label": "Claude 3.5 Sonnet"},
    {"id": "llama3.2", "role": "chat", "source": "offline_catalog", "label": "Llama 3.2 (Ollama)"},
]


def _model_listing(model_id: str, spec: Any) -> dict[str, Any]:
    cloud_id = (getattr(spec, "cloud_model_id", None) or "").strip()
    if cloud_id:
        cloud_provider = (getattr(spec, "cloud_inference_provider", None) or "").strip() or "jina_cloud"
        return {
            "id": model_id,
            "role": spec.role,
            "source": "offline_catalog",
            "tier": spec.tier,
            "label": model_id.split("/")[-1],
            "installed": True,
            "ready": True,
            "status": "cloud_byok",
            "provider": cloud_provider,
            "requires_credential": True,
            "cloud_model_id": cloud_id,
            "server_id": None,
        }
    server_id = catalog_server_for_model(model_id)
    availability = model_availability_on_server(server_id, model_id, role=spec.role)
    return {
        "id": model_id,
        "role": spec.role,
        "source": "offline_catalog",
        "tier": spec.tier,
        "label": model_id.split("/")[-1],
        "installed": availability["installed"],
        "ready": availability["ready"],
        "status": availability["status"],
        "provider": "local",
        "requires_credential": False,
        "server_id": server_id or None,
    }


def list_offline_models(*, role: str | None = None) -> list[dict[str, Any]]:
    if role == "chat":
        from local_rag.db.model_catalog_store import is_model_catalog_enabled, list_active_models
        from local_rag.db.model_catalog_types import ModelClass

        if is_model_catalog_enabled():
            chat_rows = [
                *list_active_models(model_class=ModelClass.ONLINE_LLM),
                *list_active_models(model_class=ModelClass.OFFLINE_LLM),
            ]
            if chat_rows:
                return [
                    {
                        "id": row.repo_id,
                        "role": "chat",
                        "source": "offline_catalog",
                        "label": row.display_name,
                        "provider": row.provider_tag or "local",
                    }
                    for row in chat_rows
                ]
        return list(_OFFLINE_CHAT_MODELS)
    catalog = load_catalog()
    out: list[dict[str, Any]] = []
    for model_id, spec in catalog.items():
        if role and spec.role != role:
            continue
        out.append(_model_listing(model_id, spec))
    return sorted(out, key=lambda x: x["id"])


async def list_live_models(
    *,
    role: str,
    credential_id: str,
) -> list[dict[str, Any]]:
    """Fetch models from provider using stored credential."""
    cred = get_credential_secret(credential_id)
    if cred is None:
        raise ValueError("Credential not found")
    base_url = cred.get("base_url") or "https://api.openai.com"
    api_key = str(cred.get("api_key", ""))
    from local_rag.design.providers_client import detect_provider, fetch_openai_compatible_models
    provider = detect_provider(base_url)
    names = await fetch_openai_compatible_models(base_url, api_key)
    return [
        {
            "id": name,
            "role": role,
            "source": "provider",
            "provider": provider,
            "label": name,
        }
        for name in names
    ]


def list_builder_models(
    *,
    role: str | None = None,
    source: str = "offline",
) -> list[dict[str, Any]]:
    if source == "offline":
        return list_offline_models(role=role)
    return list_offline_models(role=role)
