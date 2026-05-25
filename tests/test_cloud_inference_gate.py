"""Tests for archived cloud gate helpers in ``local_rag.cloud.gate``."""

import unittest
from unittest.mock import patch

from local_rag import config, reranker
from local_rag.cloud.gate import (
    InferenceStackError,
    assert_llm_provider_allowed,
    is_cloud_inference_enabled,
    normalize_cloud_only_env,
    normalize_local_only_env,
    validate_config_stack,
)


class CloudGateArchivedTestCase(unittest.TestCase):
    def test_is_cloud_inference_disabled_by_default(self) -> None:
        with patch.object(config, "CLOUD_INFERENCE_ENABLED", False, create=True):
            self.assertFalse(is_cloud_inference_enabled())

    def test_normalize_local_only_env_clears_cloud_keys_when_disabling(self) -> None:
        updates = normalize_local_only_env({
            "CLOUD_INFERENCE_ENABLED": "false",
            "TIR_ENABLED": "true",
            "EMBEDDING_PROVIDER": "gemini",
            "RERANK_PROVIDER": "jina",
            "LLM_PROVIDER": "openai",
            "LLM_API_KEY": "sk-test",
            "LLM_MODEL": "gpt-4o",
        })
        self.assertEqual(updates["TIR_ENABLED"], "false")
        self.assertEqual(updates["EMBEDDING_PROVIDER"], "local")
        self.assertEqual(updates["RERANK_PROVIDER"], "local")
        self.assertEqual(updates["LLM_PROVIDER"], "")
        self.assertEqual(updates["LLM_API_KEY"], "")
        self.assertEqual(updates["LLM_MODEL"], "")

    def test_normalize_cloud_only_env_clears_ollama_when_enabling(self) -> None:
        updates = normalize_cloud_only_env({
            "CLOUD_INFERENCE_ENABLED": "true",
            "LLM_PROVIDER": "ollama",
            "LLM_MODEL": "llama3.2",
        })
        self.assertEqual(updates["LLM_PROVIDER"], "")
        self.assertEqual(updates["LLM_MODEL"], "")

    def test_normalize_skips_partial_save_without_cloud_key(self) -> None:
        updates = normalize_local_only_env({"QUERY_VARIANT_MODE": "full"})
        self.assertEqual(updates, {"QUERY_VARIANT_MODE": "full"})

    def test_rerank_always_uses_local_path(self) -> None:
        class DummyResult:
            def __init__(self, doc: str) -> None:
                self.document = doc
                self.rerank_score = 0.0

        results = [DummyResult("a"), DummyResult("b")]
        with patch.object(reranker, "_effective_local_rerank", return_value=results) as mock_local:
            reranker.rerank("query", results, top_n=2)
            mock_local.assert_called_once()

    def test_assert_llm_rejects_cloud_provider_in_local_mode(self) -> None:
        with self.assertRaises(InferenceStackError):
            assert_llm_provider_allowed("openai", cloud_enabled=False)

    def test_assert_llm_rejects_ollama_in_cloud_mode(self) -> None:
        with self.assertRaises(InferenceStackError):
            assert_llm_provider_allowed("ollama", cloud_enabled=True)

    def test_validate_config_rejects_local_rerank_in_cloud_mode(self) -> None:
        with self.assertRaises(InferenceStackError):
            validate_config_stack({
                "CLOUD_INFERENCE_ENABLED": "true",
                "EMBEDDING_PROVIDER": "gemini",
                "GEMINI_API_KEY": "key",
                "RERANK_PROVIDER": "local",
                "TIR_ENABLED": "false",
            })

    def test_gemini_rerank_raises_without_api_key(self) -> None:
        from local_rag.cloud.rerankers import gemini as gemini_reranker

        class DummyResult:
            def __init__(self, doc: str) -> None:
                self.document = doc
                self.rerank_score = 0.0

        results = [DummyResult("a")]
        with patch.object(
            __import__("local_rag.runtime_config.access", fromlist=["runtime_str"]),
            "runtime_str",
            lambda key, default="": "" if key == "GEMINI_API_KEY" else default,
        ):
            with self.assertRaises(InferenceStackError):
                gemini_reranker.gemini_rerank("q", results, top_n=1, instruction="")


if __name__ == "__main__":
    unittest.main()
