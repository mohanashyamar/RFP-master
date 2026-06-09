"""Chroma backup strategy (P3-05)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_backup_scripts_exist() -> None:
    backup = ROOT / "scripts" / "backup" / "backup-chroma.sh"
    restore = ROOT / "scripts" / "backup" / "restore-chroma.sh"
    assert backup.is_file()
    assert restore.is_file()
    backup_text = backup.read_text(encoding="utf-8")
    assert "CHROMA_BACKUP_BUCKET" in backup_text
    assert "tar -C" in backup_text
    assert "s3://" in backup_text


def test_kustomization_includes_chroma_backup() -> None:
    text = (ROOT / "k8s" / "kustomization.yaml").read_text(encoding="utf-8")
    assert "chroma-backup-cronjob.yaml" in text
    assert "chroma-backup-configmap.yaml" in text
    assert "chroma-backup-scripts" in text


def test_chroma_backup_cronjob_schedule() -> None:
    text = (ROOT / "k8s" / "chroma-backup-cronjob.yaml").read_text(encoding="utf-8")
    assert "kind: CronJob" in text
    assert 'schedule: "0 2 * * *"' in text
    assert "chroma-data-chroma-0" in text
    assert "CHROMA_BACKUP_QUIESCE" in (ROOT / "k8s" / "chroma-backup-configmap.yaml").read_text(
        encoding="utf-8"
    )


def test_sla_and_runbook_exist() -> None:
    sla = (ROOT / "docs" / "sla.md").read_text(encoding="utf-8")
    assert "RPO" in sla and "24 hours" in sla
    assert "RTO" in sla and "4 hours" in sla
    runbook = (ROOT / "docs" / "runbooks" / "chroma-restore.md").read_text(encoding="utf-8")
    assert "restore-chroma.sh" in runbook


def test_adr_002_vector_backend() -> None:
    adr = (ROOT / "docs" / "adr" / "002-vector-backend.md").read_text(encoding="utf-8")
    assert "50" in adr
    assert "pgvector" in adr.lower()
