"""Stage objects from an S3 bucket prefix into ingest staging."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from local_rag.ingest.connectors.base import IngestConnector
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
from local_rag.logger import log


def _download_extra_args() -> dict[str, str]:
    owner = os.environ.get("AWS_EXPECTED_BUCKET_OWNER", "").strip()
    if not owner:
        return {}
    return {"ExpectedBucketOwner": owner}


def _normalized_prefix(prefix: str) -> str:
    if prefix and not prefix.endswith("/"):
        return f"{prefix}/"
    return prefix


def _stage_matching_objects(
    client,
    *,
    bucket: str,
    prefix: str,
    staging_dir: Path,
    allowed: frozenset[str],
    extra_args: dict[str, str],
) -> list[Path]:
    paginator = client.get_paginator("list_objects_v2")
    prefix = _normalized_prefix(prefix)
    staged: list[Path] = []
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get("Contents") or []:
            staged_path = _stage_object_if_allowed(
                client,
                bucket=bucket,
                prefix=prefix,
                item=item,
                staging_dir=staging_dir,
                allowed=allowed,
                extra_args=extra_args,
            )
            if staged_path is not None:
                staged.append(staged_path)
    return staged


def _stage_object_if_allowed(
    client,
    *,
    bucket: str,
    prefix: str,
    item: dict,
    staging_dir: Path,
    allowed: frozenset[str],
    extra_args: dict[str, str],
) -> Path | None:
    key = str(item.get("Key") or "")
    if not key or key.endswith("/"):
        return None
    suffix = Path(key).suffix.lower()
    if suffix not in allowed:
        return None
    rel = key[len(prefix):] if prefix and key.startswith(prefix) else key
    from local_rag.security.paths import resolve_path_under_root

    try:
        dest = resolve_path_under_root(staging_dir / rel, staging_dir)
    except ValueError as exc:
        log.warning("S3 connector skipped path-traversal key bucket=%s key=%s: %s", bucket, key, exc)
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    client.download_file(bucket, key, str(dest), ExtraArgs=extra_args or None)
    last_modified = item.get("LastModified")
    if isinstance(last_modified, datetime):
        ts = last_modified.timestamp()
        os.utime(dest, (ts, ts))
    return dest


def _parse_s3_uri(value: str) -> tuple[str, str]:
    text = (value or "").strip()
    if text.startswith("s3://"):
        text = text[5:]
    parts = text.split("/", 1)
    bucket = parts[0].strip()
    prefix = parts[1].strip("/") if len(parts) > 1 else ""
    if not bucket:
        raise ValueError("S3 bucket name is required.")
    return bucket, prefix


class S3BucketConnector(IngestConnector):
    """Download objects under a bucket prefix into a local staging directory."""

    def __init__(self, *, bucket: str, prefix: str = "") -> None:
        self._bucket = bucket.strip()
        self._prefix = prefix.strip("/")

    @classmethod
    def from_source(cls, source: str | Path) -> S3BucketConnector:
        if isinstance(source, Path):
            source = str(source)
        bucket, prefix = _parse_s3_uri(source)
        return cls(bucket=bucket, prefix=prefix)

    def stage_files(
        self,
        source: Path,
        staging_dir: Path,
        *,
        extensions: frozenset[str] | None = None,
    ) -> tuple[list[Path], list[Path]]:
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("boto3 is required for the S3 connector") from exc
        connector = self.from_source(source)
        allowed = extensions or SUPPORTED_EXTENSIONS
        staging_dir = staging_dir.resolve()
        staging_dir.mkdir(parents=True, exist_ok=True)
        client = boto3.client("s3")
        extra_args = _download_extra_args()
        staged = _stage_matching_objects(
            client,
            bucket=connector._bucket,
            prefix=connector._prefix,
            staging_dir=staging_dir,
            allowed=allowed,
            extra_args=extra_args,
        )
        log.info(
            "[connector:s3] staged %s file(s) from s3://%s/%s",
            len(staged),
            connector._bucket,
            connector._prefix,
        )
        return staged, [staging_dir]


def run_s3_bucket_connector(
    source: str,
    staging_dir: Path,
    *,
    clean_first: bool = False,
    extensions: frozenset[str] | None = None,
    sweep_removed_sources: bool = True,
    cleanup_staging: bool = True,
):
    connector = S3BucketConnector.from_source(source)
    return connector.run_ingest(
        Path(source),
        staging_dir,
        clean_first=clean_first,
        extensions=extensions,
        sweep_removed_sources=sweep_removed_sources,
        cleanup_staging=cleanup_staging,
    )
