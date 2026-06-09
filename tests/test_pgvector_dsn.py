"""PGVECTOR_DSN separation from management DATABASE_URL."""

from __future__ import annotations

import pytest

from local_rag.design.schema import PlatformDesign
from local_rag.design.validator import validate_platform_design
from local_rag.db.pgvector_pool import is_pgvector_dsn_configured, resolve_pgvector_dsn


def test_resolve_pgvector_dsn_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PGVECTOR_DSN", "postgresql://v:secret@vector-host:5432/vectors")
    assert resolve_pgvector_dsn() == "postgresql://v:secret@vector-host:5432/vectors"
    assert is_pgvector_dsn_configured() is True


def test_resolve_pgvector_dsn_empty_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGVECTOR_DSN", raising=False)
    assert resolve_pgvector_dsn() == ""
    assert is_pgvector_dsn_configured() is False


def test_design_validator_requires_pgvector_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGVECTOR_DSN", raising=False)
    design = PlatformDesign.from_dict({
        "blocks": {
            "vector_store": {"provider": "pgvector"},
        },
    })
    issues = validate_platform_design(design)
    codes = {issue.code for issue in issues}
    assert "DESIGN_PGVECTOR_NO_DSN" in codes


def test_design_validator_accepts_pgvector_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PGVECTOR_DSN", "postgresql://u:p@localhost/vectors")
    design = PlatformDesign.from_dict({
        "blocks": {
            "vector_store": {"provider": "pgvector"},
        },
    })
    issues = validate_platform_design(design)
    assert not any(issue.code == "DESIGN_PGVECTOR_NO_DSN" for issue in issues)


def test_management_migration_006_is_noop() -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "006_kb_chunks_pgvector.py"
    spec = importlib.util.spec_from_file_location("mgmt_006", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.upgrade() is None
    assert module.downgrade() is None
