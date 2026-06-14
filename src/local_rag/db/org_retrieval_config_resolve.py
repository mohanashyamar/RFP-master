"""Resolve per-org retrieval tuning into runtime env updates."""

from __future__ import annotations

import os

from local_rag.db.org_retrieval_config_store import get_org_retrieval_config
from local_rag.db.org_retrieval_config_types import ORG_RETRIEVAL_TUNING_KEYS
from local_rag.settings_schema import BUILTIN_DEFAULTS


def platform_retrieval_defaults() -> dict[str, str]:
    from local_rag.runtime_config.profile import load_deployment_profile
    from local_rag.runtime_config.resolver import project_root

    merged: dict[str, str] = {}
    for key in ORG_RETRIEVAL_TUNING_KEYS:
        if key in BUILTIN_DEFAULTS:
            merged[key] = str(BUILTIN_DEFAULTS[key])
    merged.update(load_deployment_profile(project_root(), None))
    for key in ORG_RETRIEVAL_TUNING_KEYS:
        raw = os.getenv(key)
        if raw is not None and str(raw).strip():
            merged[key] = str(raw).strip()
    return {key: merged[key] for key in ORG_RETRIEVAL_TUNING_KEYS if key in merged}


def org_retrieval_env_updates(org_id: str | None) -> dict[str, str]:
    oid = (org_id or "").strip()
    if not oid:
        return {}
    row = get_org_retrieval_config(oid)
    if row is None or not row.values:
        return {}
    return dict(row.values)


def effective_org_retrieval_payload(org_id: str) -> dict[str, object]:
    defaults = platform_retrieval_defaults()
    row = get_org_retrieval_config(org_id)
    overrides = row.values if row else {}
    effective = {**defaults, **overrides}
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None and bool(overrides),
        "values": effective,
        "overrides": overrides,
        "platform_defaults": defaults,
    }
