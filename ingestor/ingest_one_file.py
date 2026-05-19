"""Deprecated: import from local_rag instead."""
import warnings
warnings.warn(
    "core is deprecated; pip install local-rag and use local_rag",
    DeprecationWarning,
    stacklevel=2,
)
from local_rag.ingest.ingest_one_file import *  # noqa: F403,F401
