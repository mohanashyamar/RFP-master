"""Model and LLM config fields."""

from __future__ import annotations

from local_rag.core.config_registry.types import ConfigFieldSpec, ConfigTier

_MODEL_MANIFEST_ALWAYS = True

# Manifest retrieval.profile → RETRIEVAL_PRESET (retrieval tuning presets).
RETRIEVAL_PROFILE_TO_PRESET: dict[str, str] = {
    "balanced": "recommended",
    "fast": "recommended",
    "precise": "higher_accuracy",
    "quality": "higher_accuracy",
    "strict": "higher_accuracy",
}


def retrieval_preset_for_profile(profile: str) -> str | None:
    """Map ``retrieval.profile`` to a valid ``RETRIEVAL_PRESET`` id, or None if unknown."""
    key = str(profile or "").strip().lower()
    if not key:
        return None
    return RETRIEVAL_PROFILE_TO_PRESET.get(key)

MODEL_FIELDS: tuple[ConfigFieldSpec, ...] = (
    ConfigFieldSpec(
        env_key="RETRIEVAL_PRESET",
        tier=ConfigTier.PRESET,
        default="recommended",
        rag_attr="retrieval.preset",
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="EMBEDDING_MODEL",
        tier=ConfigTier.MANIFEST,
        default="",
        rag_attr="models.embedding_model",
        manifest_path="embedding.model",
        manifest_always_emits=_MODEL_MANIFEST_ALWAYS,
        settings_save=True,
        api_put_allowed=True,
        requires_restart=True,
    ),
    ConfigFieldSpec(
        env_key="RERANKER_MODEL",
        tier=ConfigTier.MANIFEST,
        default="",
        rag_attr="models.reranker_model",
        manifest_path="retrieval.rerank.model",
        manifest_always_emits=_MODEL_MANIFEST_ALWAYS,
        settings_save=True,
        api_put_allowed=True,
        requires_restart=True,
    ),
    ConfigFieldSpec(
        env_key="EMBEDDING_QUERY_FAMILY",
        tier=ConfigTier.MANIFEST,
        default="bge",
        rag_attr="models.embedding_query_family",
        manifest_path="embedding.family",
        manifest_always_emits=_MODEL_MANIFEST_ALWAYS,
        settings_save=True,
        api_put_allowed=True,
        requires_restart=True,
    ),
    ConfigFieldSpec(
        env_key="EMBEDDING_INFERENCE_PROVIDER",
        tier=ConfigTier.MANIFEST,
        default="model_server",
        rag_attr="models.embedding_inference_provider",
        manifest_path="embedding.provider",
        settings_save=True,
        api_put_allowed=True,
        requires_restart=True,
    ),
    ConfigFieldSpec(
        env_key="RERANKER_INFERENCE_PROVIDER",
        tier=ConfigTier.MANIFEST,
        default="model_server",
        rag_attr="models.reranker_inference_provider",
        manifest_path="retrieval.rerank.provider",
        settings_save=True,
        api_put_allowed=True,
        requires_restart=True,
    ),
    ConfigFieldSpec(
        env_key="JINA_API_KEY",
        tier=ConfigTier.SECRET,
        default="",
        rag_attr="models.jina_api_key",
        secret=True,
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="COHERE_API_KEY",
        tier=ConfigTier.SECRET,
        default="",
        rag_attr="models.cohere_api_key",
        secret=True,
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="LLM_PROVIDER",
        tier=ConfigTier.MANIFEST,
        default="",
        rag_attr="models.llm_provider",
        manifest_path="generation.provider",
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="LLM_API_KEY",
        tier=ConfigTier.SECRET,
        default="",
        rag_attr="models.llm_api_key",
        secret=True,
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="LLM_MODEL",
        tier=ConfigTier.MANIFEST,
        default="",
        rag_attr="models.llm_model",
        manifest_path="generation.model",
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="LLM_BASE_URL",
        tier=ConfigTier.SETTINGS_UI,
        default="",
        rag_attr="models.llm_base_url",
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="LLM_MAX_OUTPUT_TOKENS",
        tier=ConfigTier.MANIFEST,
        default="8192",
        rag_attr="models.llm_max_output_tokens",
        manifest_path="generation.max_output_tokens",
        settings_save=True,
        api_put_allowed=True,
        live_apply_safe=True,
    ),
    ConfigFieldSpec(
        env_key="GROUNDING_CHECK_MODE",
        tier=ConfigTier.MANIFEST,
        default="auto",
        rag_attr="models.grounding_check_mode",
        manifest_path="generation.adaptive.grounding_check",
        api_put_allowed=True,
        live_apply_safe=True,
    ),
)
