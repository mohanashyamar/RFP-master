"""Runtime model probing for unknown HF ids."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.compatibility.catalog import get_model_spec
from local_rag.index.embedding_functions import resolve_local_embedding_family


@dataclass(frozen=True)
class ProbeResult:
    model_id: str
    dimensions: int | None
    embedding_family: str | None
    tier: str
    max_input_tokens: int | None
    probed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "dimensions": self.dimensions,
            "embedding_family": self.embedding_family,
            "tier": self.tier,
            "max_input_tokens": self.max_input_tokens,
            "probed": self.probed,
        }


_KNOWN_DIMS: dict[str, int] = {
    "bge-small": 384,
    "bge-base": 768,
    "minilm": 384,
}


def _infer_dimensions_from_name(model_id: str) -> int | None:
    lower = model_id.lower()
    for key, dim in _KNOWN_DIMS.items():
        if key in lower:
            return dim
    return None


def probe_model(model_id: str, *, load_weights: bool = False) -> ProbeResult:
    """
    Resolve dimensions for a model id.

    Curated models use catalog.json. Unknown ids use name heuristics;
    optional ``load_weights`` loads SentenceTransformer briefly (expensive).
    """
    curated = get_model_spec(model_id)
    if curated and curated.dimensions is not None:
        return ProbeResult(
            model_id=model_id,
            dimensions=curated.dimensions,
            embedding_family=curated.embedding_family or resolve_local_embedding_family(model_id),
            tier=curated.tier,
            max_input_tokens=curated.max_input_tokens,
            probed=False,
        )
    dims = _infer_dimensions_from_name(model_id)
    if dims is not None:
        return ProbeResult(
            model_id=model_id,
            dimensions=dims,
            embedding_family=resolve_local_embedding_family(model_id),
            tier="probed",
            max_input_tokens=512,
            probed=True,
        )
    if load_weights:
        try:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(model_id)
            dim = int(model.get_sentence_embedding_dimension())
            return ProbeResult(
                model_id=model_id,
                dimensions=dim,
                embedding_family=resolve_local_embedding_family(model_id),
                tier="probed",
                max_input_tokens=512,
                probed=True,
            )
        except Exception:
            pass
    return ProbeResult(
        model_id=model_id,
        dimensions=None,
        embedding_family=resolve_local_embedding_family(model_id),
        tier="probed",
        max_input_tokens=None,
        probed=False,
    )
