"""Immutable read-only view of merged runtime configuration."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class RuntimeSettings:
    """Snapshot of effective config string values (env + manifest merge)."""

    values: Mapping[str, str]

    def get(self, key: str, default: str = "") -> str:
        return str(self.values.get(key, default))

    def __getitem__(self, key: str) -> str:
        return self.values[key]


def runtime_settings_from_dict(values: dict[str, str]) -> RuntimeSettings:
    return RuntimeSettings(values=MappingProxyType(dict(values)))
