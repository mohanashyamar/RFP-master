"""RAG Builder design layer — canvas manifests compiled to workspace + project YAML."""

from local_rag.design.compiler import compile_all, compile_library, compile_platform
from local_rag.design.loader import (
    load_library_design,
    load_platform_design,
    save_library_design,
    save_platform_design,
)
from local_rag.design.schema import LibraryDesign, PlatformDesign, default_platform_design
from local_rag.design.validator import validate_library_design, validate_platform_design

__all__ = [
    "LibraryDesign",
    "PlatformDesign",
    "compile_all",
    "compile_library",
    "compile_platform",
    "default_platform_design",
    "load_library_design",
    "load_platform_design",
    "save_library_design",
    "save_platform_design",
    "validate_library_design",
    "validate_platform_design",
]
