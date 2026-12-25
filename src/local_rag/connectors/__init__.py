"""Wave 4 enterprise connectors package."""

from __future__ import annotations

import httpx

from local_rag.connectors.base import (
    SUPPORTED_CONNECTOR_TYPES,
    BaseConnector,
    ConnectionTestResult,
    ConnectorConfig,
    ConnectorDocument,
    ConnectorError,
    SyncCursor,
    SyncStats,
    compute_content_hash,
)
from local_rag.connectors.github import GitHubConnector
from local_rag.connectors.google_drive import GoogleDriveConnector
from local_rag.connectors.notion import NotionConnector
from local_rag.connectors.slack import SlackConnector
from local_rag.connectors.web_crawler import SSRFBlockedError, WebCrawlerConnector, validate_crawl_url

_REGISTRY: dict[str, type[BaseConnector]] = {
    "google_drive": GoogleDriveConnector,
    "notion": NotionConnector,
    "slack": SlackConnector,
    "github": GitHubConnector,
    "web_crawler": WebCrawlerConnector,
}


def get_connector_class(connector_type: str) -> type[BaseConnector]:
    ctype = str(connector_type or "").strip().lower()
    cls = _REGISTRY.get(ctype)
    if cls is None:
        raise ConnectorError(f"Unsupported connector_type: {connector_type!r}")
    return cls


def create_connector(
    connector_config: ConnectorConfig,
    *,
    http_client: httpx.Client | None = None,
) -> BaseConnector:
    cls = get_connector_class(connector_config.connector_type)
    return cls(connector_config, http_client=http_client)


__all__ = [
    "BaseConnector",
    "ConnectionTestResult",
    "ConnectorConfig",
    "ConnectorDocument",
    "ConnectorError",
    "GitHubConnector",
    "GoogleDriveConnector",
    "NotionConnector",
    "SSRFBlockedError",
    "SUPPORTED_CONNECTOR_TYPES",
    "SlackConnector",
    "SyncCursor",
    "SyncStats",
    "WebCrawlerConnector",
    "compute_content_hash",
    "create_connector",
    "get_connector_class",
    "validate_crawl_url",
]
