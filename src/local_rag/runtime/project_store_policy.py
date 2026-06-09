"""Enforce PROJECT_STORE=postgres on cloud runtimes."""

from __future__ import annotations

import os

_LOCAL_YAML_STORE_DEPLOY_PROFILES = frozenset({"dev-docker", "dev", "local", "dev-local"})


def is_cloud_runtime() -> bool:
    """True when the process runs in Kubernetes or a non-local deploy profile."""
    if os.getenv("KUBERNETES_SERVICE_HOST", "").strip():
        return True
    deploy_profile = os.getenv("SMARTD_DEPLOY_PROFILE", "").strip().lower()
    if not deploy_profile:
        return False
    return deploy_profile not in _LOCAL_YAML_STORE_DEPLOY_PROFILES


def project_store_backend() -> str:
    return os.getenv("PROJECT_STORE", "yaml").strip().lower()


def validate_cloud_project_store() -> None:
    """Refuse YAML-on-disk project store outside local development."""
    if not is_cloud_runtime():
        return
    store = project_store_backend()
    if store == "postgres":
        return
    deploy_profile = os.getenv("SMARTD_DEPLOY_PROFILE", "").strip() or "(unset)"
    raise RuntimeError(
        "PROJECT_STORE=postgres is required for cloud deployments. "
        f"Got PROJECT_STORE={store!r} with SMARTD_DEPLOY_PROFILE={deploy_profile!r}. "
        "YAML-on-disk project storage is for local development only."
    )
