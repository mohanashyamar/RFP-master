"""Comprehensive, tracked organization data purge for soft- and hard-delete."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log


@dataclass
class OrgCleanupReport:
    org_id: str
    cancelled_ingests: int = 0
    revoked_keys: int = 0
    invalidated_users: int = 0
    revoked_sessions: int = 0
    deleted_ingest_documents: int = 0
    purged_dlq: int = 0
    purged_bm25: bool = False
    purged_query_cache: bool = False
    purged_uploads: bool = False
    vector_purge: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "org_id": self.org_id,
            "cancelled_ingests": self.cancelled_ingests,
            "revoked_keys": self.revoked_keys,
            "invalidated_users": self.invalidated_users,
            "revoked_sessions": self.revoked_sessions,
            "deleted_ingest_documents": self.deleted_ingest_documents,
            "purged_dlq": self.purged_dlq,
            "purged_bm25": self.purged_bm25,
            "purged_query_cache": self.purged_query_cache,
            "purged_uploads": self.purged_uploads,
            "vector_purge": dict(self.vector_purge),
            "errors": list(self.errors),
        }


def _cancel_org_ingests(org_id: str, project_ids: list[str], report: OrgCleanupReport) -> None:
    namespaces = {pid for pid in project_ids if pid}
    namespaces.add(org_id)
    try:
        from api.ingest_jobs import job_store

        for ns in namespaces:
            if job_store.request_cancel(ns):
                report.cancelled_ingests += 1
    except Exception as exc:
        log.debug("[org_cleanup] local ingest cancel skipped org_id=%s: %s", org_id, exc)

    try:
        from api.jobs.ingest_queue import finalize_ingest_reservation, set_ingest_cancel_requested

        for ns in namespaces:
            set_ingest_cancel_requested(ns, org_id=org_id)
            finalize_ingest_reservation(ns, org_id=org_id)
    except Exception as exc:
        log.debug("[org_cleanup] redis ingest cancel skipped org_id=%s: %s", org_id, exc)


def _revoke_org_keys_and_sessions(org_id: str, report: OrgCleanupReport) -> None:
    if not is_postgres_store_enabled():
        return
    try:
        from local_rag.security.api_key_cache import invalidate_api_key_cache
        from local_rag.security.postgres_api_keys import revoke_api_keys_for_org

        report.revoked_keys = int(revoke_api_keys_for_org(org_id) or 0)
        invalidate_api_key_cache()
    except Exception as exc:
        msg = f"api_key_revocation: {exc}"
        report.errors.append(msg)
        log.error("[org_cleanup] %s org_id=%s", msg, org_id)

    try:
        from local_rag.security.user_scope_cache import invalidate_user_scope_cache

        with get_postgres_connection(bypass_rls=True) as conn:
            ensure_schema(conn)
            user_rows = conn.execute(
                "SELECT DISTINCT user_id FROM user_org_grants WHERE org_id = %s",
                (org_id,),
            ).fetchall()
            user_ids = [str(r[0]) for r in user_rows if r and r[0]]
            for uid in user_ids:
                other = conn.execute(
                    "SELECT 1 FROM user_org_grants WHERE user_id = %s AND org_id <> %s LIMIT 1",
                    (uid, org_id),
                ).fetchone()
                if other is None:
                    cur = conn.execute(
                        """
                        UPDATE refresh_tokens
                        SET revoked_at = now()
                        WHERE user_id = %s AND revoked_at IS NULL
                        """,
                        (uid,),
                    )
                    report.revoked_sessions += int(cur.rowcount or 0)
                    conn.execute(
                        "UPDATE users SET token_version = token_version + 1 WHERE id = %s",
                        (uid,),
                    )
            conn.commit()
        for uid in user_ids:
            invalidate_user_scope_cache(uid)
            report.invalidated_users += 1
    except Exception as exc:
        msg = f"session_revocation: {exc}"
        report.errors.append(msg)
        log.error("[org_cleanup] %s org_id=%s", msg, org_id)


def _purge_ingest_documents_and_dlq(org_id: str, report: OrgCleanupReport) -> None:
    if is_postgres_store_enabled():
        try:
            with get_postgres_connection(bypass_rls=True) as conn:
                ensure_schema(conn)
                cur = conn.execute("DELETE FROM ingest_documents WHERE org_id = %s", (org_id,))
                conn.commit()
                report.deleted_ingest_documents = int(cur.rowcount or 0)
        except Exception as exc:
            msg = f"ingest_documents_purge: {exc}"
            report.errors.append(msg)
            log.error("[org_cleanup] %s org_id=%s", msg, org_id)

    redis_url = os.getenv("REDIS_URL", "").strip()
    if redis_url:
        try:
            import redis
            from api.jobs.ingest_queue_models import org_ingest_dlq_key

            client = redis.from_url(redis_url, decode_responses=True)
            dlq_key = org_ingest_dlq_key(org_id)
            report.purged_dlq = int(client.llen(dlq_key) or 0)
            client.delete(dlq_key)
        except Exception as exc:
            msg = f"dlq_purge: {exc}"
            report.errors.append(msg)
            log.warning("[org_cleanup] %s org_id=%s", msg, org_id)


def _purge_caches_and_disk(org_id: str, *, remove_uploads: bool, report: OrgCleanupReport) -> None:
    try:
        from local_rag.index.bm25_sidecar import reset_bm25_sidecar

        reset_bm25_sidecar()
        report.purged_bm25 = True
    except Exception as exc:
        report.errors.append(f"bm25_cache_reset: {exc}")

    try:
        from local_rag.vectorstore.query_cache import get_hybrid_query_cache

        cache = get_hybrid_query_cache()
        with cache._lock:
            cache._entries.clear()
        report.purged_query_cache = True
    except Exception as exc:
        report.errors.append(f"query_cache_clear: {exc}")

    if remove_uploads:
        try:
            from local_rag.org.storage import remove_org_workspace

            remove_org_workspace(org_id)
            report.purged_uploads = True
        except Exception as exc:
            msg = f"disk_purge: {exc}"
            report.errors.append(msg)
            log.error("[org_cleanup] %s org_id=%s", msg, org_id)


def purge_org_data_for_deletion(
    org_id: str,
    *,
    project_ids: list[str] | None = None,
    revoke_keys: bool = True,
    remove_uploads: bool = False,
) -> OrgCleanupReport:
    """Synchronously cancel ingests and purge all tenant data stores for org_id."""
    report = OrgCleanupReport(org_id=org_id)
    pids = list(project_ids or [])

    _cancel_org_ingests(org_id, pids, report)
    if revoke_keys:
        _revoke_org_keys_and_sessions(org_id, report)

    try:
        from local_rag.org.vector_lifecycle import deprovision_org_vector_backend

        report.vector_purge = deprovision_org_vector_backend(org_id, project_ids=pids)
    except Exception as exc:
        msg = f"vector_purge: {exc}"
        report.errors.append(msg)
        log.error("[org_cleanup] %s org_id=%s", msg, org_id)

    _purge_ingest_documents_and_dlq(org_id, report)
    _purge_caches_and_disk(org_id, remove_uploads=remove_uploads, report=report)

    log.info(
        "[org_cleanup] Completed org_id=%s cancelled_ingests=%d revoked_keys=%d "
        "deleted_docs=%d errors=%d",
        org_id,
        report.cancelled_ingests,
        report.revoked_keys,
        report.deleted_ingest_documents,
        len(report.errors),
    )
    return report
