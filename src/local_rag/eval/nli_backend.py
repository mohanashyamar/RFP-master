"""Optional local NLI cross-encoder backend for claim-level faithfulness scoring.

Uses sentence_transformers.CrossEncoder (e.g. cross-encoder/nli-deberta-v3-small)
only when explicitly enabled via LOCAL_RAG_FAITHFULNESS_BACKEND=nli (or auto when
a local model path is configured via LOCAL_RAG_NLI_MODEL). Falls back cleanly to
None so the calibrated $0 default verifier runs with zero extra dependencies.
"""

from __future__ import annotations

import math
import os
import threading
from dataclasses import dataclass
from typing import Any

from local_rag.logger import log

DEFAULT_NLI_MODEL = "cross-encoder/nli-deberta-v3-small"

_lock = threading.Lock()
_cached_model: Any = None
_load_attempted = False
_cached_model_name: str = ""


@dataclass(frozen=True, slots=True)
class NLIScore:
    """Normalized 3-way NLI probabilities for a (premise, hypothesis) pair."""

    entailment: float
    contradiction: float
    neutral: float


def _softmax(logits: list[float]) -> list[float]:
    if not logits:
        return []
    peak = max(logits)
    exps = [math.exp(x - peak) for x in logits]
    total = sum(exps) or 1.0
    return [v / total for v in exps]


def _nli_requested(explicit_backend: str | None = None) -> bool:
    mode = (explicit_backend or os.getenv("LOCAL_RAG_FAITHFULNESS_BACKEND", "calibrated")).strip().lower()
    if mode in {"nli", "nli_cross_encoder", "cross_encoder"}:
        return True
    if mode == "auto":
        return bool(os.getenv("LOCAL_RAG_NLI_MODEL", "").strip())
    return False


def _load_cross_encoder() -> Any:
    global _cached_model, _load_attempted, _cached_model_name
    model_name = os.getenv("LOCAL_RAG_NLI_MODEL", DEFAULT_NLI_MODEL).strip() or DEFAULT_NLI_MODEL
    if _load_attempted and _cached_model_name == model_name:
        return _cached_model
    with _lock:
        if _load_attempted and _cached_model_name == model_name:
            return _cached_model
        _load_attempted = True
        _cached_model_name = model_name
        try:
            from sentence_transformers import CrossEncoder

            from local_rag.runtime.model_download_guard import hf_loader_kwargs, require_local_model

            require_local_model(model_name)
            _cached_model = CrossEncoder(model_name, **hf_loader_kwargs())
            log.info("[eval.nli] Loaded CrossEncoder NLI model=%s", model_name)
        except Exception as exc:
            log.info("[eval.nli] NLI CrossEncoder unavailable (%s); using calibrated verifier", exc)
            _cached_model = None
    return _cached_model


def is_nli_backend_available(explicit_backend: str | None = None) -> bool:
    if not _nli_requested(explicit_backend):
        return False
    return _load_cross_encoder() is not None


def score_claim_passage_nli(
    claim: str,
    passage: str,
    *,
    explicit_backend: str | None = None,
) -> NLIScore | None:
    """Return NLI probabilities for (passage, claim) or None if unavailable."""
    if not _nli_requested(explicit_backend):
        return None
    model = _load_cross_encoder()
    if model is None:
        return None
    try:
        raw = model.predict([(passage, claim)])
        row = raw[0] if hasattr(raw, "__len__") and len(raw) > 0 else None
        if row is None or len(row) < 3:
            return None
        probs = _softmax([float(row[0]), float(row[1]), float(row[2])])
        id2label = getattr(getattr(model, "model", None), "config", None)
        label_map = getattr(id2label, "id2label", None) or {}
        if label_map:
            by_name = {str(v).lower(): probs[int(k)] for k, v in label_map.items() if int(k) < len(probs)}
            entail = by_name.get("entailment", probs[1])
            contra = by_name.get("contradiction", probs[0])
            neutral = by_name.get("neutral", probs[2])
            return NLIScore(entailment=entail, contradiction=contra, neutral=neutral)
        return NLIScore(contradiction=probs[0], entailment=probs[1], neutral=probs[2])
    except Exception as exc:
        log.warning("[eval.nli] NLI inference failed; falling back: %s", exc)
        return None
