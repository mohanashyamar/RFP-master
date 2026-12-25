"""Registry and runtime helpers for org document connectors."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from local_rag.db.org_connector_catalog_store import decrypt_org_connector_credentials
from local_rag.db.org_connector_catalog_types import (
    CONNECTOR_TYPE_LOCAL_FOLDER,
    CONNECTOR_TYPE_S3,
    OrgConnectorCatalogRow,
)
from local_rag.ingest.connectors.local_folder import LocalFolderConnector
from local_rag.ingest.connectors.paths import path_under_connector_root
from local_rag.ingest.connectors.s3_bucket import _parse_s3_uri
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS


def connector_source_path(row: OrgConnectorCatalogRow) -> Path | str:
    config = row.config or {}
    if row.connector_type == CONNECTOR_TYPE_LOCAL_FOLDER:
        raw = str(config.get("source_path") or "").strip()
        if not raw:
            raise ValueError("local_folder connector requires config.source_path")
        return Path(raw).expanduser()
    if row.connector_type == CONNECTOR_TYPE_S3:
        bucket = str(config.get("bucket") or "").strip()
        prefix = str(config.get("prefix") or "").strip().strip("/")
        if not bucket:
            raise ValueError("s3 connector requires config.bucket")
        return f"s3://{bucket}/{prefix}" if prefix else f"s3://{bucket}"
    raise ValueError(f"Unsupported connector_type: {row.connector_type}")


def _s3_client_for_row(row: OrgConnectorCatalogRow):
    try:
        import boto3
    except ImportError as exc:
        raise RuntimeError("boto3 is required for the S3 connector") from exc
    creds = decrypt_org_connector_credentials(row)
    kwargs: dict[str, Any] = {}
    access_key = str(creds.get("access_key_id") or "").strip()
    secret_key = str(creds.get("secret_access_key") or "").strip()
    session_token = str(creds.get("session_token") or "").strip()
    if access_key and secret_key:
        kwargs["aws_access_key_id"] = access_key
        kwargs["aws_secret_access_key"] = secret_key
    if session_token:
        kwargs["aws_session_token"] = session_token
    endpoint = str(creds.get("endpoint_url") or os.getenv("AWS_ENDPOINT_URL", "")).strip()
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("s3", **kwargs)


def _expected_bucket_owner(row: OrgConnectorCatalogRow) -> str:
    creds = decrypt_org_connector_credentials(row)
    owner = str(creds.get("expected_bucket_owner") or os.getenv("AWS_EXPECTED_BUCKET_OWNER", "")).strip()
    return owner


def stage_org_connector_files(
    row: OrgConnectorCatalogRow,
    staging_dir: Path,
    *,
    extensions: frozenset[str] | None = None,
) -> tuple[list[Path], list[Path]]:
    allowed = extensions or SUPPORTED_EXTENSIONS
    staging_dir = staging_dir.resolve()
    staging_dir.mkdir(parents=True, exist_ok=True)
    source = connector_source_path(row)
    if row.connector_type == CONNECTOR_TYPE_LOCAL_FOLDER:
        if not isinstance(source, Path):
            raise ValueError("Invalid local folder source.")
        from local_rag.ingest.connectors.paths import connector_allowed_roots

        if not connector_allowed_roots():
            raise ValueError("Folder sync is not enabled. Set CONNECTOR_ALLOWED_ROOTS on the server.")
        if not path_under_connector_root(source):
            raise ValueError("Source path is outside allowed connector roots.")
        return LocalFolderConnector().stage_files(source, staging_dir, extensions=allowed)
    if row.connector_type == CONNECTOR_TYPE_S3:
        bucket, prefix = _parse_s3_uri(str(source))
        client = _s3_client_for_row(row)
        owner = _expected_bucket_owner(row)
        extra_args = {"ExpectedBucketOwner": owner} if owner else {}
        from local_rag.ingest.connectors import s3_bucket as s3_mod

        staged = s3_mod._stage_matching_objects(
            client,
            bucket=bucket,
            prefix=prefix,
            staging_dir=staging_dir,
            allowed=allowed,
            extra_args=extra_args,
        )
        return staged, [staging_dir]
    raise ValueError(f"Unsupported connector_type: {row.connector_type}")


def _test_local_folder_connector(row: OrgConnectorCatalogRow) -> dict[str, object]:
    source = connector_source_path(row)
    if not isinstance(source, Path):
        raise ValueError("Invalid local folder source.")
    if not source.is_dir():
        raise ValueError("Source path is not a directory.")
    if not path_under_connector_root(source):
        raise ValueError("Source path is outside allowed connector roots.")
    return {"ok": True, "connector_type": row.connector_type, "source_path": str(source)}


def _test_s3_connector(row: OrgConnectorCatalogRow) -> dict[str, object]:
    source = str(connector_source_path(row))
    bucket, prefix = _parse_s3_uri(source)
    client = _s3_client_for_row(row)
    owner = _expected_bucket_owner(row)
    kwargs: dict[str, Any] = {"Bucket": bucket, "MaxKeys": 1}
    if prefix:
        kwargs["Prefix"] = prefix if prefix.endswith("/") else f"{prefix}/"
    if owner:
        kwargs["ExpectedBucketOwner"] = owner
    client.list_objects_v2(**kwargs)
    return {"ok": True, "connector_type": row.connector_type, "bucket": bucket, "prefix": prefix}


def test_org_connector(row: OrgConnectorCatalogRow) -> dict[str, object]:
    if not row.enabled:
        raise ValueError("Connector is disabled.")
    if row.connector_type == CONNECTOR_TYPE_LOCAL_FOLDER:
        return _test_local_folder_connector(row)
    if row.connector_type == CONNECTOR_TYPE_S3:
        return _test_s3_connector(row)
    raise ValueError(f"Unsupported connector_type: {row.connector_type}")
