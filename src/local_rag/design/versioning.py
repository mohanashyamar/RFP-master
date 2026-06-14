"""Optimistic concurrency for platform and library design documents."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DesignVersionConflict:
    stored_version: int
    expected_version: int
    design: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "stored_version": self.stored_version,
            "expected_version": self.expected_version,
            "design": self.design,
        }


_IF_MATCH_RE = re.compile(r'^W/?"(?P<v>\d+)"$|^(?P<v2>\d+)$')


def format_design_etag(version: int) -> str:
    return f'W/"{int(version)}"'


def parse_if_match(header: str | None) -> int | None:
    if not header:
        return None
    token = header.strip()
    if not token:
        return None
    if token == "*":
        return None
    match = _IF_MATCH_RE.match(token)
    if not match:
        return None
    raw = match.group("v") or match.group("v2")
    return int(raw)


def resolve_expected_version(
    *,
    if_match: str | None,
    body_version: int | None,
) -> int | None:
    parsed = parse_if_match(if_match)
    if parsed is not None:
        return parsed
    if body_version is not None and int(body_version) > 0:
        return int(body_version)
    return None


def check_version_conflict(
    stored_version: int,
    expected_version: int | None,
    *,
    force: bool = False,
) -> None:
    if force or expected_version is None:
        return
    if int(stored_version) != int(expected_version):
        raise ValueError(
            f"Design version conflict: stored={stored_version}, expected={expected_version}",
        )


def bump_design_version(stored_version: int) -> int:
    return max(int(stored_version), 0) + 1
