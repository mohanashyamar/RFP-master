"""Core protocol, data types, and base class for Wave 4 enterprise connectors."""

from __future__ import annotations

import hashlib
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

SUPPORTED_CONNECTOR_TYPES: tuple[str, ...] = (
    "google_drive",
    "notion",
    "slack",
    "github",
    "web_crawler",
)


def compute_content_hash(title: str, content: str) -> str:
    """Compute a stable SHA-256 hash over normalized document title and content."""
    payload = f"{(title or '').strip()}\n{(content or '').strip()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass
class SyncCursor:
    """Opaque incremental sync cursor persisted between runs."""

    value: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.value, "extra": dict(self.extra)}

    @classmethod
    def from_dict(cls, raw: Any) -> "SyncCursor":
        if not isinstance(raw, dict):
            return cls()
        extra = raw.get("extra")
        return cls(
            value=str(raw.get("value") or ""),
            extra=dict(extra) if isinstance(extra, dict) else {},
        )


@dataclass
class ConnectorConfig:
    """Runtime configuration passed to a connector instance."""

    connector_id: str
    org_id: str
    project_id: str
    connector_type: str
    name: str
    config: dict[str, Any] = field(default_factory=dict)
    credentials: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    sync_interval_minutes: int = 0
    cursor: SyncCursor = field(default_factory=SyncCursor)


@dataclass
class ConnectorDocument:
    """A single document or tombstone emitted by a connector."""

    external_id: str
    title: str
    content: str = ""
    content_type: str = "text/markdown"
    source_url: str = ""
    updated_at: str = ""
    content_hash: str = ""
    acl_emails: tuple[str, ...] = ()
    acl_roles: tuple[str, ...] = ()
    visibility: str = "open"
    deleted: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.external_id = str(self.external_id or "").strip()
        self.title = str(self.title or self.external_id or "Untitled").strip()
        self.visibility = (
            "restricted" if str(self.visibility or "").strip().lower() == "restricted" else "open"
        )
        self.acl_emails = tuple(
            sorted({str(e).strip().lower() for e in self.acl_emails if str(e).strip()})
        )
        self.acl_roles = tuple(
            sorted({str(r).strip().lower() for r in self.acl_roles if str(r).strip()})
        )
        if not self.deleted and not self.content_hash:
            self.content_hash = compute_content_hash(self.title, self.content)


@dataclass
class ConnectionTestResult:
    """Outcome of a live connector health/authentication check."""

    ok: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "message": self.message,
            "details": dict(self.details),
        }


@dataclass
class SyncStats:
    """Counters and errors produced by a single connector sync run."""

    items_seen: int = 0
    items_added: int = 0
    items_updated: int = 0
    items_skipped: int = 0
    items_deleted: int = 0
    errors: list[str] = field(default_factory=list)
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "items_seen": self.items_seen,
            "items_added": self.items_added,
            "items_updated": self.items_updated,
            "items_skipped": self.items_skipped,
            "items_deleted": self.items_deleted,
            "errors": list(self.errors),
            "duration_ms": self.duration_ms,
        }


class ConnectorError(RuntimeError):
    """Raised when a connector encounters a configuration or upstream API error."""


class BaseConnector(ABC):
    """Abstract base class for all enterprise data-source connectors."""

    connector_type: str = ""
    _max_retries: int = 3
    _base_backoff_s: float = 0.05

    def __init__(
        self,
        connector_config: ConnectorConfig,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.connector_config = connector_config
        self.cfg = dict(connector_config.config or {})
        self.creds = dict(connector_config.credentials or {})
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=False,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "BaseConnector":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _request_with_retry(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
    ) -> httpx.Response:
        """Execute an HTTP request with bounded retry on 429 and transient 5xx."""
        last_exc: Exception | None = None
        for attempt in range(self._max_retries):
            try:
                resp = self._client.request(
                    method,
                    url,
                    headers=headers,
                    params=params,
                    json=json_body,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt + 1 >= self._max_retries:
                    raise ConnectorError(f"HTTP transport error for {url}: {exc}") from exc
                time.sleep(self._base_backoff_s * (2**attempt))
                continue

            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                if attempt + 1 >= self._max_retries:
                    return resp
                retry_after_raw = resp.headers.get("Retry-After", "").strip()
                delay = self._base_backoff_s * (2**attempt)
                if retry_after_raw.isdigit():
                    delay = min(float(retry_after_raw), 2.0)
                time.sleep(delay)
                continue
            return resp

        raise ConnectorError(f"Request failed after retries: {last_exc}")

    @abstractmethod
    def test_connection(self) -> ConnectionTestResult:
        """Verify credentials and upstream reachability."""

    @abstractmethod
    def fetch_changes(
        self,
        cursor: SyncCursor | None = None,
        *,
        full_sync: bool = False,
    ) -> tuple[list[ConnectorDocument], SyncCursor]:
        """Fetch new, updated, or deleted documents since cursor."""
