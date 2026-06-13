"""Per-organization secret sidecar (orgs/{org_id}/.env)."""

from __future__ import annotations

from pathlib import Path

from dotenv import dotenv_values, set_key

from local_rag.workspace.loader import workspace_root

ORG_ENV_FILENAME = ".env"
JINA_API_KEY_ENV = "JINA_API_KEY"
COHERE_API_KEY_ENV = "COHERE_API_KEY"

_ORG_INFERENCE_PROVIDER_KEYS = frozenset({
    "EMBEDDING_INFERENCE_PROVIDER",
    "RERANKER_INFERENCE_PROVIDER",
})


def org_env_path(org_id: str) -> Path:
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    root = workspace_root() / "orgs" / oid
    root.mkdir(parents=True, exist_ok=True)
    return root / ORG_ENV_FILENAME


def read_org_env(org_id: str) -> dict[str, str]:
    path = org_env_path(org_id)
    if not path.is_file():
        return {}
    raw = dotenv_values(path)
    return {str(k): str(v).strip() for k, v in raw.items() if k and v is not None and str(v).strip()}


def read_org_secret(org_id: str, key: str) -> str:
    return read_org_env(org_id).get(key, "").strip()


def write_org_secret(org_id: str, key: str, value: str) -> Path:
    env_key = (key or "").strip()
    if not env_key:
        raise ValueError("key is required")
    path = org_env_path(org_id)
    if not path.is_file():
        path.write_text("# Organization inference secrets\n", encoding="utf-8")
    set_key(str(path), env_key, value)
    return path


def mask_org_inference_secrets(org_id: str) -> dict[str, bool]:
    env = read_org_env(org_id)
    return {
        "jina_api_key_configured": bool(env.get(JINA_API_KEY_ENV, "").strip()),
        "cohere_api_key_configured": bool(env.get(COHERE_API_KEY_ENV, "").strip()),
    }


def org_inference_env_updates(org_id: str | None) -> dict[str, str]:
    """Non-secret inference provider overrides from org sidecar (API keys use model catalog)."""
    oid = (org_id or "").strip()
    if not oid:
        return {}
    env = read_org_env(oid)
    return {k: env[k] for k in _ORG_INFERENCE_PROVIDER_KEYS if env.get(k, "").strip()}
