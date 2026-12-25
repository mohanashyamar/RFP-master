"""Follow-up fixes from the kernel and API audit."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.db.org_connector_catalog_types import CONNECTOR_TYPE_LOCAL_FOLDER, OrgConnectorCatalogRow
from local_rag.index.dense.pgvector_store import validate_pgvector_table_name
from local_rag.ingest.connectors.local_folder import LocalFolderConnector
from local_rag.ingest.connectors.org_connector_registry import stage_org_connector_files


def _row(source: Path) -> OrgConnectorCatalogRow:
    return OrgConnectorCatalogRow(
        id="conn-1",
        org_id="org-a",
        connector_type=CONNECTOR_TYPE_LOCAL_FOLDER,
        display_name="Folder",
        config={"source_path": str(source)},
        credentials_enc=None,
        enabled=True,
        last_synced_at=None,
        error_message=None,
        created_at=None,
        updated_at=None,
    )


def test_org_connector_stage_rejects_path_outside_allowed_roots(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "outside"
    source.mkdir()
    (source / "note.txt").write_text("secret", encoding="utf-8")
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    monkeypatch.setenv("CONNECTOR_ALLOWED_ROOTS", str(allowed))
    row = _row(source)
    staging = tmp_path / "stage"
    with pytest.raises(ValueError, match="outside allowed connector roots"):
        stage_org_connector_files(row, staging)


def test_local_folder_stage_skips_symlink(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    real = tmp_path / "secret.txt"
    real.write_text("outside", encoding="utf-8")
    link = source / "secret.txt"
    link.symlink_to(real)
    kept = source / "notes.txt"
    kept.write_text("inside", encoding="utf-8")
    staged, _roots = LocalFolderConnector().stage_files(source, tmp_path / "stage")
    assert [path.name for path in staged] == ["notes.txt"]


def test_pgvector_table_name_rejects_sql() -> None:
    assert validate_pgvector_table_name("kb_chunks") == "kb_chunks"
    bad_name = "kb_chunks; drop table users"
    with pytest.raises(ValueError, match="Invalid pgvector table name"):
        validate_pgvector_table_name(bad_name)
