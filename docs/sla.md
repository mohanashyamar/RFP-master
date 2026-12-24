# Service levels

These targets apply to the Chroma backup and restore path documented in the Kubernetes runbooks.

- **RPO:** 24 hours. The Chroma backup CronJob runs daily, so a restore can lose at most one day of index writes.
- **RTO:** 4 hours. Restore from the latest successful backup, including download, extract, and service restart, is targeted to finish within four hours.

See [runbooks/chroma-restore.md](runbooks/chroma-restore.md).
