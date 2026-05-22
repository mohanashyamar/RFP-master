"""Answer generation from retrieved context (manifest-driven)."""

from local_rag.generation.config import GenerationConfig, generation_from_manifest
from local_rag.generation.pipeline import GenerationPipeline, retrieve_and_generate

__all__ = [
    "GenerationConfig",
    "GenerationPipeline",
    "generation_from_manifest",
    "retrieve_and_generate",
]
