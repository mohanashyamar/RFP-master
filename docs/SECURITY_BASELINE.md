# Security baseline (platform)

Conditional / baseline profile for vector DB + MCP path:

| Control | Setting |
|---------|---------|
| Local inference gate | `CLOUD_INFERENCE_ENABLED=false`, `MCP_REQUIRE_LOCAL_INFERENCE=true` |
| Log redaction | `MCP_LOG_REDACT=true` (default) |
| Optional DB encryption | `RFP_DB_ENCRYPTION_KEY` |
| Retrieval audit | `RETRIEVAL_AUDIT_ENABLED=true` |
| Dependency audit | `scripts/run_pip_audit.ps1` — see [DEPENDENCY_AUDIT.md](DEPENDENCY_AUDIT.md) |
| Data destruction | [DATA_DESTRUCTION.md](DATA_DESTRUCTION.md) |

Bench API/UI is not in production security scope unless explicitly expanded.
