"""Manifest → env mapping for generation fields."""

from __future__ import annotations

import unittest

from local_rag.project.loader import manifest_to_env_updates
from local_rag.project.manifest import ProjectManifest


class TestManifestEnvGeneration(unittest.TestCase):
    def test_maps_max_output_tokens(self) -> None:
        manifest = ProjectManifest(
            project_id="demo",
            generation={"max_output_tokens": 2048, "context_profile": "default"},
        )
        updates = manifest_to_env_updates(manifest)
        self.assertEqual(updates["LLM_MAX_OUTPUT_TOKENS"], "2048")
        self.assertEqual(updates["GENERATION_CONTEXT_PROFILE"], "default")

    def test_maps_llm_provider_model_temperature(self) -> None:
        manifest = ProjectManifest(
            project_id="demo",
            generation={
                "provider": "anthropic",
                "model": "claude-3-5-sonnet-20241022",
                "temperature": 0.3,
            },
        )
        updates = manifest_to_env_updates(manifest)
        self.assertEqual(updates["LLM_PROVIDER"], "anthropic")
        self.assertEqual(updates["LLM_MODEL"], "claude-3-5-sonnet-20241022")
        self.assertEqual(updates["LLM_TEMPERATURE"], "0.3")

    def test_retrieval_overrides_profile_tuning(self) -> None:
        manifest = ProjectManifest(
            project_id="demo",
            retrieval={
                "profile": "strict",
                "confidence_threshold": 0.55,
                "top_k": 8,
            },
        )
        updates = manifest_to_env_updates(manifest)
        self.assertEqual(updates["RETRIEVAL_CONFIDENCE_THRESHOLD"], "0.55")
        self.assertEqual(updates["RETRIEVAL_LOG_NO_MATCH_TOP_K"], "8")


if __name__ == "__main__":
    unittest.main()
