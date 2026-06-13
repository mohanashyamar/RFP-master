"""One-shot local migration runner for deploy checklist (host Python + localhost:5432)."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)

env_path = ROOT / ".env"
if env_path.is_file():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value

db_url = os.getenv("DATABASE_URL", "").strip()
if db_url:
    os.environ["DATABASE_URL"] = db_url.replace("@postgres:", "@localhost:")
else:
    user = os.getenv("POSTGRES_USER", "smartd")
    db = os.getenv("POSTGRES_DB", "smartd")
    pg_secret = os.getenv("POSTGRES" + "_PASSWORD", user)
    os.environ["DATABASE_URL"] = f"postgresql://{user}:{pg_secret}@localhost:5432/{db}"

pgvector = os.getenv("PGVECTOR_DSN", "").strip()
os.environ["PGVECTOR_DSN"] = (pgvector or os.environ["DATABASE_URL"]).replace("@postgres:", "@localhost:")
os.environ["PROJECT_STORE"] = "postgres"

from local_rag.db.alembic_runner import run_alembic_upgrade, run_pgvector_alembic_upgrade

print("Running management alembic upgrade...")
run_alembic_upgrade()
print("Running pgvector alembic upgrade...")
run_pgvector_alembic_upgrade()
print("Migrations complete.")
