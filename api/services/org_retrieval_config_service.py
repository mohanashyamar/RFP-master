"""Business logic for org retrieval tuning configuration."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_retrieval_config_resolve import effective_org_retrieval_payload
from local_rag.db.org_retrieval_config_store import delete_org_retrieval_config, upsert_org_retrieval_config
from local_rag.db.org_retrieval_config_types import ORG_RETRIEVAL_TUNING_KEYS
from local_rag.db.organization_store import ensure_organization


def get_org_retrieval_config(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_retrieval_payload(org_id)


def patch_org_retrieval_config(
    org_id: str,
    *,
    values: dict[str, str] | None = None,
    reset_to_platform_defaults: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    if reset_to_platform_defaults:
        delete_org_retrieval_config(org_id)
        return get_org_retrieval_config(org_id)
    if values is not None:
        unknown = sorted(set(values.keys()) - set(ORG_RETRIEVAL_TUNING_KEYS))
        if unknown:
            raise ValueError(f"Unsupported retrieval tuning keys: {', '.join(unknown)}")
    upsert_org_retrieval_config(org_id, values=values or {}, merge=True)
    return get_org_retrieval_config(org_id)


def delete_org_retrieval(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_retrieval_config(org_id)
    return get_org_retrieval_config(org_id)
