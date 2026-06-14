"""Org connector catalog tests."""

from __future__ import annotations

import pytest

from local_rag.db.org_connector_catalog_types import CONNECTOR_TYPE_LOCAL_FOLDER, CONNECTOR_TYPE_S3
from local_rag.ingest.connectors.org_connector_registry import connector_source_path


def test_connector_source_path_local_folder() -> None:
    from local_rag.db.org_connector_catalog_types import OrgConnectorCatalogRow

    row = OrgConnectorCatalogRow(
        id="c1",
        org_id="acme",
        connector_type=CONNECTOR_TYPE_LOCAL_FOLDER,
        display_name="Docs",
        config={"source_path": "/data/docs"},
        credentials_enc=None,
        enabled=True,
        last_synced_at=None,
        error_message=None,
        created_at=None,
        updated_at=None,
    )
    assert str(connector_source_path(row)).endswith("docs")


def test_connector_source_path_s3() -> None:
    from local_rag.db.org_connector_catalog_types import OrgConnectorCatalogRow

    row = OrgConnectorCatalogRow(
        id="c2",
        org_id="acme",
        connector_type=CONNECTOR_TYPE_S3,
        display_name="Bucket",
        config={"bucket": "my-bucket", "prefix": "incoming/"},
        credentials_enc=None,
        enabled=True,
        last_synced_at=None,
        error_message=None,
        created_at=None,
        updated_at=None,
    )
    assert connector_source_path(row) == "s3://my-bucket/incoming"


def test_connector_source_path_requires_bucket() -> None:
    from local_rag.db.org_connector_catalog_types import OrgConnectorCatalogRow

    row = OrgConnectorCatalogRow(
        id="c3",
        org_id="acme",
        connector_type=CONNECTOR_TYPE_S3,
        display_name="Bucket",
        config={},
        credentials_enc=None,
        enabled=True,
        last_synced_at=None,
        error_message=None,
        created_at=None,
        updated_at=None,
    )
    with pytest.raises(ValueError, match="bucket"):
        connector_source_path(row)
