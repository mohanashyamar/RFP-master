# Chroma restore

Restore a Chroma data directory from a backup archive with `scripts/backup/restore-chroma.sh`.

```bash
scripts/backup/restore-chroma.sh s3://<bucket>/chroma/<timestamp>/chroma-<timestamp>.tar.gz
```

The script downloads or reads the archive, extracts it into the Chroma data directory, and leaves the service ready to start. Confirm `/api/health/ready` after the restore.

RPO and RTO are recorded in [../sla.md](../sla.md).
