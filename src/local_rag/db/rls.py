"""Postgres row-level security session helpers."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Any, Generator

from local_rag.logger import log
from local_rag.org.context import get_active_org_id

RLS_ORG_SETTING = "app.current_org_id"
SMARTD_APP_ROLE = "smartd_app"
SMARTD_ADMIN_ROLE = "smartd_admin"

_conn_rls_lock = threading.Lock()
_conn_rls_state: dict[int, tuple[bool, str | None]] = {}


def _unwrap_connection(conn: Any) -> Any:
    return conn._raw_conn if isinstance(conn, RLSAwareConnection) else conn


def is_postgres_rls_enabled() -> bool:
    if os.getenv("POSTGRES_RLS_ENABLED", "").strip().lower() in {"0", "false", "no"}:
        return False
    return os.getenv("PROJECT_STORE", "").strip().lower() == "postgres"


def get_connection_rls_context(conn: Any) -> tuple[bool, str | None] | None:
    """Return the recorded (bypass_rls, org_id) for conn if tracked."""
    raw = _unwrap_connection(conn)
    with _conn_rls_lock:
        return _conn_rls_state.get(id(raw))


def _record_connection_rls_context(conn: Any, *, bypass_rls: bool, org_id: str | None) -> None:
    raw = _unwrap_connection(conn)
    with _conn_rls_lock:
        _conn_rls_state[id(raw)] = (bypass_rls, org_id)


def _clear_connection_rls_context(conn: Any) -> None:
    raw = _unwrap_connection(conn)
    with _conn_rls_lock:
        _conn_rls_state.pop(id(raw), None)


def _is_transaction_aborted(conn: Any) -> bool:
    raw = _unwrap_connection(conn)
    info = getattr(raw, "info", None)
    status = getattr(info, "transaction_status", None)
    if status is None:
        return False
    return getattr(status, "name", None) == "INERROR" or status == 3


def configure_connection_rls(
    conn: Any,
    *,
    bypass_rls: bool,
    org_id: str | None = None,
) -> None:
    """Apply per-connection role and tenant setting for RLS policies."""
    if not is_postgres_rls_enabled():
        return
    raw = _unwrap_connection(conn)
    role = SMARTD_ADMIN_ROLE if bypass_rls else SMARTD_APP_ROLE
    try:
        raw.execute(f"SET LOCAL ROLE {role}")
    except Exception as exc:
        raise RuntimeError(f"Postgres role {role} could not be set.") from exc
    if bypass_rls:
        _record_connection_rls_context(raw, bypass_rls=True, org_id=None)
        return
    resolved_org = (org_id if org_id is not None else (get_active_org_id() or "")).strip()
    raw.execute(
        "SELECT set_config(%s, %s, true)",
        (RLS_ORG_SETTING, resolved_org),
    )
    _record_connection_rls_context(raw, bypass_rls=False, org_id=resolved_org)


def commit_preserving_rls(conn: Any) -> None:
    """Commit the current transaction and immediately re-apply tracked RLS settings."""
    raw = _unwrap_connection(conn)
    prior = get_connection_rls_context(raw)
    raw.commit()
    if prior is not None:
        configure_connection_rls(raw, bypass_rls=prior[0], org_id=prior[1])


def rollback_preserving_rls(conn: Any) -> None:
    """Rollback the current transaction and immediately re-apply tracked RLS settings."""
    raw = _unwrap_connection(conn)
    prior = get_connection_rls_context(raw)
    raw.rollback()
    if prior is not None:
        configure_connection_rls(raw, bypass_rls=prior[0], org_id=prior[1])


class RLSAwareConnection:
    """Thin proxy ensuring commit()/rollback() never silently drop SET LOCAL RLS context."""

    __slots__ = ("_raw_conn",)

    def __init__(self, conn: Any) -> None:
        self._raw_conn = _unwrap_connection(conn)

    def commit(self) -> None:
        commit_preserving_rls(self._raw_conn)

    def rollback(self) -> None:
        rollback_preserving_rls(self._raw_conn)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._raw_conn, name)

    def __enter__(self) -> RLSAwareConnection:
        self._raw_conn.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        return self._raw_conn.__exit__(exc_type, exc, tb)


@contextmanager
def tenant_transaction(conn: Any) -> Generator[Any, None, None]:
    """Run statements in a transaction while preserving SET LOCAL RLS context on exit."""
    try:
        yield conn
    except Exception:
        rollback_preserving_rls(conn)
        raise
    else:
        commit_preserving_rls(conn)


def reset_connection_rls(conn: Any) -> None:
    """Safely reset connection role without masking an active SQL error."""
    raw = _unwrap_connection(conn)
    try:
        if not is_postgres_rls_enabled():
            return
        if _is_transaction_aborted(raw):
            try:
                raw.rollback()
            except Exception as exc:
                log.debug("[db] Rollback before RESET ROLE failed: %s", exc)
                return
        try:
            raw.execute("RESET ROLE")
        except Exception as exc:
            log.debug("[db] RESET ROLE failed, rolling back before retry: %s", exc)
            try:
                raw.rollback()
                raw.execute("RESET ROLE")
            except Exception as retry_exc:
                log.debug("[db] RESET ROLE retry failed: %s", retry_exc)
    finally:
        _clear_connection_rls_context(raw)


async def configure_connection_rls_async(
    conn: Any,
    *,
    bypass_rls: bool,
    org_id: str | None = None,
) -> None:
    """Apply per-connection role and tenant setting for async psycopg connections."""
    if not is_postgres_rls_enabled():
        return
    raw = _unwrap_connection(conn)
    role = SMARTD_ADMIN_ROLE if bypass_rls else SMARTD_APP_ROLE
    try:
        await raw.execute(f"SET LOCAL ROLE {role}")
    except Exception as exc:
        raise RuntimeError(f"Postgres role {role} could not be set.") from exc
    if bypass_rls:
        _record_connection_rls_context(raw, bypass_rls=True, org_id=None)
        return
    resolved_org = (org_id if org_id is not None else (get_active_org_id() or "")).strip()
    await raw.execute(
        "SELECT set_config(%s, %s, true)",
        (RLS_ORG_SETTING, resolved_org),
    )
    _record_connection_rls_context(raw, bypass_rls=False, org_id=resolved_org)


async def commit_preserving_rls_async(conn: Any) -> None:
    """Commit the current async transaction and re-apply tracked RLS settings."""
    raw = _unwrap_connection(conn)
    prior = get_connection_rls_context(raw)
    await raw.commit()
    if prior is not None:
        await configure_connection_rls_async(raw, bypass_rls=prior[0], org_id=prior[1])


async def rollback_preserving_rls_async(conn: Any) -> None:
    """Rollback the current async transaction and re-apply tracked RLS settings."""
    raw = _unwrap_connection(conn)
    prior = get_connection_rls_context(raw)
    await raw.rollback()
    if prior is not None:
        await configure_connection_rls_async(raw, bypass_rls=prior[0], org_id=prior[1])


async def reset_connection_rls_async(conn: Any) -> None:
    """Safely reset async connection role without masking an active SQL error."""
    raw = _unwrap_connection(conn)
    try:
        if not is_postgres_rls_enabled():
            return
        if _is_transaction_aborted(raw):
            try:
                await raw.rollback()
            except Exception as exc:
                log.debug("[db] Async rollback before RESET ROLE failed: %s", exc)
                return
        try:
            await raw.execute("RESET ROLE")
        except Exception as exc:
            log.debug("[db] Async RESET ROLE failed, rolling back before retry: %s", exc)
            try:
                await raw.rollback()
                await raw.execute("RESET ROLE")
            except Exception as retry_exc:
                log.debug("[db] Async RESET ROLE retry failed: %s", retry_exc)
    finally:
        _clear_connection_rls_context(raw)
