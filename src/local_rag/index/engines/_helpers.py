"""Shared helpers for vector engine adapters."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from typing import Any

from local_rag.index.chunk_schema import coerce_metadata_row
from local_rag.index.filters import assert_filter_org_compatible
from local_rag.index.vector_validation import validate_vector
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError

_PGVECTOR_TABLE_COLUMNS = frozenset({
    "chunk_id",
    "org_id",
    "project_id",
    "collection",
    "source",
    "document_text",
    "metadata",
    "content_hash",
})

_MAX_RETRY_ATTEMPTS = 5
_INITIAL_BACKOFF_SECONDS = 0.25


def require_non_empty_org_id(org_id: str, *, operation: str) -> str:
    """Validate tenant org_id before any vector operation."""
    oid = (org_id or "").strip()
    if not oid:
        log.error("[vector_engine] org_id missing operation=%s", operation)
        raise OrgIsolationError("org_id is required for vector engine operations.")
    return oid


def merge_org_filter(org_id: str, filter_dict: dict | None) -> dict:
    """Inject mandatory org_id equality into a Chroma-shaped filter AST."""
    oid = require_non_empty_org_id(org_id, operation="merge_org_filter")
    org_clause = {"org_id": {"$eq": oid}}
    if not filter_dict:
        return org_clause
    assert_filter_org_compatible(oid, filter_dict)
    if len(filter_dict) == 1 and "$and" in filter_dict and isinstance(filter_dict["$and"], list):
        clauses = list(filter_dict["$and"])
        clauses.append(org_clause)
        return {"$and": clauses}
    return {"$and": [dict(filter_dict), org_clause]}


def vector_literal(embedding: list[float]) -> str:
    checked = validate_vector(embedding, label="embedding")
    return "[" + ",".join(str(v) for v in checked) + "]"


def chunk_id_from_payload(payload: dict[str, Any], *, index: int) -> str:
    for key in ("chunk_id", "id"):
        value = payload.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    raise ValueError(f"payload at index {index} missing chunk_id or id")


def payload_org_id(payload: dict[str, Any]) -> str:
    value = payload.get("org_id")
    if value is None or not str(value).strip():
        raise OrgIsolationError("payload org_id is required for upsert.")
    return str(value).strip()


def split_pgvector_metadata(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str | int | float | bool]]:
    """Separate table columns from JSONB metadata blob."""
    row = coerce_metadata_row(payload)
    table_fields: dict[str, Any] = {}
    json_meta: dict[str, str | int | float | bool] = {}
    for key, value in row.items():
        if key in _PGVECTOR_TABLE_COLUMNS:
            table_fields[key] = value
        else:
            json_meta[key] = value
    return table_fields, json_meta


def run_with_retry[T](
    operation: str,
    fn: Callable[[], T],
    *,
    collection_name: str = "",
    org_id: str = "",
    max_attempts: int = _MAX_RETRY_ATTEMPTS,
) -> T:
    """Execute a database/client call with exponential backoff on transient failures."""
    delay = _INITIAL_BACKOFF_SECONDS
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except OrgIsolationError:
            raise
        except ValueError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt >= max_attempts:
                break
            log.warning(
                "[vector_engine] transient failure operation=%s collection=%s org_id=%s "
                "attempt=%d/%d error=%s",
                operation,
                collection_name,
                org_id,
                attempt,
                max_attempts,
                exc,
            )
            time.sleep(delay)
            delay = min(delay * 2.0, 8.0)
    assert last_exc is not None
    log.error(
        "[vector_engine] operation failed operation=%s collection=%s org_id=%s error=%s",
        operation,
        collection_name,
        org_id,
        last_exc,
    )
    raise last_exc


def iter_slice_batches(
    ids: list[str],
    vectors: list[list[float]],
    documents: list[str],
    payloads: list[dict[str, Any]],
    *,
    batch_size: int,
) -> Iterator[tuple[list[str], list[list[float]], list[str], list[dict[str, Any]]]]:
    capped = max(1, int(batch_size))
    total = len(ids)
    for start in range(0, total, capped):
        end = start + capped
        yield ids[start:end], vectors[start:end], documents[start:end], payloads[start:end]


def metadata_json(payload: dict[str, Any]) -> str:
    return json.dumps(coerce_metadata_row(payload))
