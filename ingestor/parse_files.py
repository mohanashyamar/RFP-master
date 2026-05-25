"""Deprecated: import from local_rag instead."""
import warnings
warnings.warn(
    "core is deprecated; pip install local-rag and use local_rag",
    DeprecationWarning,
    stacklevel=2,
)
from local_rag.ingest.parse_files import *  # noqa: F403,F401
from local_rag import config  # noqa: F401 — legacy tests patch parse_files.config
