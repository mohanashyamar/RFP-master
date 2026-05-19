# Adoption guide

## What your team owns

- Corpus and retention policy
- MCP instructions and tool names
- Optional synonym maps (`register_synonym_variants`)
- `.env` (paths, `COLLECTION_NAME`, security profile)

## What your team does not rebuild

- Hybrid dense + BM25 merge and RRF
- Rerank pool and confidence/rescue
- Embed/rerank provider gates
- MCP bootstrap and audit hooks

## Support expectations

- Semver on `local_rag` (see `CHANGELOG.md`)
- Breaking changes announced with migration notes
- `core.*` shims deprecated; import `local_rag` in new code

## Production security profile

See [SECURITY_BASELINE.md](SECURITY_BASELINE.md), [SECURITY_DEPLOYMENT.md](SECURITY_DEPLOYMENT.md), and [DATA_DESTRUCTION.md](DATA_DESTRUCTION.md).
