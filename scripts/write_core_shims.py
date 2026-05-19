"""One-off: replace core/ and ingestor/ modules with local_rag re-export shims."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHIM = '''"""Deprecated: import from local_rag instead."""
import warnings
warnings.warn(
    "core is deprecated; pip install local-rag and use local_rag",
    DeprecationWarning,
    stacklevel=2,
)
'''
MAPPING = {
    "config.py": "local_rag.config",
    "vectorstore.py": "local_rag.vectorstore",
    "retrieval.py": "local_rag.retrieval",
    "reranker.py": "local_rag.reranker",
    "query_expansion.py": "local_rag.query_expansion",
    "formatters.py": "local_rag.formatters",
    "db_crypto.py": "local_rag.db_crypto",
    "logger.py": "local_rag.logger",
    "llm.py": "local_rag.llm",
    "retrieval_audit.py": "local_rag.retrieval_audit",
    "tool_output_sanitize.py": "local_rag.tool_output_sanitize",
}
for fname, mod in MAPPING.items():
    p = ROOT / "core" / fname
    p.write_text(SHIM + f"from {mod} import *  # noqa: F403,F401\n", encoding="utf-8")
SUB = {
    "embeddings/gemini.py": "local_rag.cloud.embeddings.gemini",
    "embeddings/tir.py": "local_rag.cloud.embeddings.tir",
    "embeddings/__init__.py": "local_rag.embeddings",
    "rerankers/gemini.py": "local_rag.cloud.rerankers.gemini",
    "rerankers/tir.py": "local_rag.cloud.rerankers.tir",
    "rerankers/jina.py": "local_rag.cloud.rerankers.jina",
    "rerankers/__init__.py": "local_rag.rerankers",
    "inference/hf_offline.py": "local_rag.inference.hf_offline",
    "inference/cloud_gate.py": "local_rag.inference.cloud_gate",
    "inference/mcp_security.py": "local_rag.inference.mcp_security",
    "inference/presets.py": "local_rag.inference.presets",
    "inference/__init__.py": "local_rag.inference",
    "security/log_policy.py": "local_rag.security.log_policy",
    "security/__init__.py": "local_rag.security",
}
for rel, mod in SUB.items():
    p = ROOT / "core" / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(SHIM + f"from {mod} import *  # noqa: F403,F401\n", encoding="utf-8")
(ROOT / "core" / "__init__.py").write_text(
    SHIM + "from local_rag import vectorstore, reranker, config, retrieval\n",
    encoding="utf-8",
)
for name in ["build_db.py", "parse_files.py", "ingest_one_file.py", "content_safety.py"]:
    p = ROOT / "ingestor" / name
    mod = "local_rag.ingest." + name.replace(".py", "")
    p.write_text(SHIM + f"from {mod} import *  # noqa: F403,F401\n", encoding="utf-8")
(ROOT / "ingestor" / "__init__.py").write_text(
    SHIM + "from local_rag.ingest import build_db, parse_files\n",
    encoding="utf-8",
)
print("shims written")
