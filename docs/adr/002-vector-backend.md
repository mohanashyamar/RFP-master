# ADR 002: Vector backend

## Status

Accepted

## Context

Nexus RAG Platform stores dense vectors in Chroma for local and single-node deployments. Postgres with pgvector is the shared data-plane option when the corpus and query load outgrow a local Chroma volume.

## Decision

- Use Chroma when the deployment is a single node and the collection stays under about 50 GB of vector data.
- Use pgvector when the platform already runs Postgres as the project store and needs tenant isolation in the same database.
- Keep the active backend selectable with `ACTIVE_VECTOR_BACKEND` (`chroma` or `pgvector`).

## Consequences

Backup, restore, and health checks follow the selected backend. Chroma filesystem backups are covered by `docs/sla.md`. pgvector backups follow the Postgres backup policy.
