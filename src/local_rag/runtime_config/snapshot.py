"""Per-request runtime configuration snapshot (canonical config surface)."""

from __future__ import annotations

import contextvars
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping

from local_rag.runtime_config.resolver import RUNTIME_STRING_KEYS, build_effective_values

_snapshot_var: contextvars.ContextVar[RuntimeSnapshot | None] = contextvars.ContextVar(
    "runtime_snapshot",
    default=None,
)


@dataclass(frozen=True)
class RuntimeSnapshot:
    """Immutable merged runtime values (defaults → profile → env → manifest)."""

    values: Mapping[str, str]

    @classmethod
    def from_values(cls, values: Mapping[str, str]) -> RuntimeSnapshot:
        merged = {k: str(values.get(k, "")) for k in RUNTIME_STRING_KEYS if k in values}
        for key, val in values.items():
            if key not in merged and val is not None:
                merged[key] = str(val)
        return cls(values=merged)

    @classmethod
    def from_manifest(cls, manifest: Any) -> RuntimeSnapshot:
        from local_rag.project.loader import manifest_to_env_updates

        base = build_effective_values(ignore_applied_project_env=manifest is not None)
        if manifest is not None:
            base.update(manifest_to_env_updates(manifest))
        return cls.from_values(base)

    @classmethod
    def current(cls) -> RuntimeSnapshot:
        snap = get_request_snapshot()
        if snap is not None:
            return snap
        return cls.from_values(build_effective_values())

    def get(self, key: str, default: str = "") -> str:
        return str(self.values.get(key, default))

    def active_vector_db_path(self, project_root: Path) -> Path:
        raw = self.get("VECTOR_DB_PATH", "vector_db").strip() or "vector_db"
        path = Path(raw)
        if path.is_absolute():
            return path
        return project_root / raw

    def active_collection_name(self) -> str:
        return self.get("COLLECTION_NAME", "smartd_kb").strip() or "smartd_kb"

    def active_tenant(self) -> str | None:
        tenant = self.get("CHROMA_TENANT", "").strip()
        return tenant or None

    def active_database(self) -> str | None:
        database = self.get("CHROMA_DATABASE", "").strip()
        return database or None

    def active_bm25_path(self, project_root: Path) -> Path:
        bm25 = self.get("BM25_PATH", "").strip()
        if bm25:
            path = Path(bm25)
            if path.is_absolute():
                return path.resolve()
            return (project_root / bm25).resolve()
        return self.active_vector_db_path(project_root)


def set_global_snapshot(snapshot: RuntimeSnapshot) -> None:
    _ = snapshot


def get_scoped_request_snapshot() -> RuntimeSnapshot | None:
    """Request-scoped snapshot only (contextvar), not the process-wide global."""
    return _snapshot_var.get()


def get_request_snapshot() -> RuntimeSnapshot | None:
    return get_scoped_request_snapshot()


def push_request_snapshot(snapshot: RuntimeSnapshot) -> contextvars.Token[RuntimeSnapshot | None]:
    return _snapshot_var.set(snapshot)


def reset_request_snapshot(token: contextvars.Token[RuntimeSnapshot | None]) -> None:
    _snapshot_var.reset(token)


@contextmanager
def runtime_snapshot_context(snapshot: RuntimeSnapshot) -> Iterator[None]:
    token = push_request_snapshot(snapshot)
    try:
        yield
    finally:
        reset_request_snapshot(token)


def get_effective_value(key: str, fallback: str = "") -> str:
    snap = get_request_snapshot()
    if snap is not None:
        return snap.get(key, fallback)
    return str(build_effective_values().get(key, fallback))
