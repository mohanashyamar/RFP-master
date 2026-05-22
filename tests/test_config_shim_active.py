"""Config module attributes track active RAGConfig after apply."""

from __future__ import annotations

import warnings
from dataclasses import replace

from local_rag import config
from local_rag.core.config_builder import (
    apply_config_to_module,
    from_values,
    get_active_rag_config,
)
from local_rag.config import PROJECT_ROOT
from local_rag.core.rag_config import ModelConfig


def test_apply_config_to_module_syncs_embedding_model() -> None:
    base = from_values({"EMBEDDING_MODEL": "BAAI/bge-small-en-v1.5"}, PROJECT_ROOT)
    custom = replace(
        base,
        models=replace(base.models, embedding_model="custom/embed-v2"),
    )
    apply_config_to_module(custom)
    assert config.EMBEDDING_MODEL == "custom/embed-v2"
    assert get_active_rag_config().models.embedding_model == "custom/embed-v2"


def test_apply_config_to_module_does_not_emit_deprecation_warning() -> None:
    base = from_values({"EMBEDDING_MODEL": "BAAI/bge-small-en-v1.5"}, PROJECT_ROOT)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        apply_config_to_module(base)
    deprecations = [w for w in caught if issubclass(w.category, DeprecationWarning)]
    assert deprecations == []


def test_reload_runtime_config_no_config_shim_deprecation() -> None:
    from local_rag.config import reload_runtime_config

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        reload_runtime_config()
    shim_warnings = [
        w
        for w in caught
        if issubclass(w.category, DeprecationWarning)
        and "Mutating config." in str(w.message)
    ]
    assert shim_warnings == []


def test_resolve_config_attr_matches_module() -> None:
    from local_rag.core.config_builder import resolve_config_attr
    base = from_values({"COLLECTION_NAME": "shim_test_coll"}, PROJECT_ROOT)
    apply_config_to_module(base)
    assert resolve_config_attr("COLLECTION_NAME") == "shim_test_coll"
    assert config.COLLECTION_NAME == "shim_test_coll"
