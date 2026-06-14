"""Types for per-organization document source connectors."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

CONNECTOR_TYPE_LOCAL_FOLDER = "local_folder"
CONNECTOR_TYPE_S3 = "s3"
SUPPORTED_CONNECTOR_TYPES = frozenset({CONNECTOR_TYPE_LOCAL_FOLDER, CONNECTOR_TYPE_S3})


@dataclass(frozen=True)
class OrgConnectorCatalogRow:
    id: str
    org_id: str
    connector_type: str
    display_name: str
    config: dict[str, Any]
    credentials_enc: str | None
    enabled: bool
    last_synced_at: datetime | None
    error_message: str | None
    created_at: datetime | None
    updated_at: datetime | None
