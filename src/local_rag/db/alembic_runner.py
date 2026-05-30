"""Run Alembic migrations when postgres store is enabled."""

from __future__ import annotations

import os
from pathlib import Path

from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log


def run_alembic_upgrade() -> None:
    if not is_postgres_store_enabled():
        return
    if os.getenv("ALEMBIC_SKIP", "").strip().lower() in {"1", "true", "yes"}:
        log.info("ALEMBIC_SKIP set; skipping database migrations.")
        return
    try:
        from alembic import command
        from alembic.config import Config
    except ImportError:
        log.warning("alembic not installed; schema ensured via ensure_schema() only.")
        return
    root = Path(__file__).resolve().parents[3]
    ini_path = root / "alembic.ini"
    if not ini_path.is_file():
        log.warning("alembic.ini not found at %s; skipping migrations.", ini_path)
        return
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(root / "alembic"))
    command.upgrade(cfg, "head")
    log.info("Alembic upgrade to head completed.")
