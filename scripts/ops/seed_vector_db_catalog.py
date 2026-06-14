"""Seed vendor-default pgvector row in vector_db_catalog (local dev)."""
from __future__ import annotations

import os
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
    pg_secret = os.getenv("POSTGRES_PASSWORD", user)
    os.environ["DATABASE_URL"] = f"postgresql://{user}:{pg_secret}@localhost:5432/{db}"

pgvector = os.getenv("PGVECTOR_DSN", "").strip()
os.environ["PGVECTOR_DSN"] = (pgvector or os.environ["DATABASE_URL"]).replace(
    "@postgres:", "@localhost:"
)
os.environ["PROJECT_STORE"] = "postgres"

from local_rag.db.vector_db_catalog_org import list_vendor_vector_dbs
from local_rag.db.vector_db_catalog_store import ensure_vendor_pgvector_default

row = ensure_vendor_pgvector_default()
if row is None:
    print("No vendor row created (catalog disabled, existing row, or missing DSN).")
else:
    print(
        f"Vendor pgvector seeded: id={row.id} "
        f"display_name={row.display_name!r} default={row.is_default}"
    )

rows = list_vendor_vector_dbs()
print(f"Vendor catalog rows: {len(rows)}")
for item in rows:
    print(
        f"  - {item.display_name!r} ({item.db_type.value}) "
        f"status={item.status.value} default={item.is_default}"
    )
