"""Manifest → env mapping for generation fields."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from local_rag.project.loader import manifest_to_env_updates
from local_rag.project.manifest import ProjectManifest

_DEFAULT_INDEX = {
    "collection": "demo_kb",
    "path": "projects/_workspace/orgs/default/vector_db",
    "tenant": "default",
    "database": "default_db",
    "bm25_path": "projects/_workspace/orgs/default/bm25/demo",
}


class TestManifestEnvGeneration(unittest.TestCase):
    def setUp(self) -> None:
        self._index_patch = patch(
            "local_rag.org.storage.resolve_vector_index_for_project",
            return_value=_DEFAULT_INDEX,
        )
        self._index_patch.start()

    def tearDown(self) -> None:
        self._index_patch.stop()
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
        self.assertEqual(updates["VECTOR_FETCH_PER_QUERY"], "10")
        self.assertEqual(updates["RETRIEVAL_CONFIDENCE_THRESHOLD"], "0.55")
        self.assertEqual(updates["RETRIEVAL_LOG_NO_MATCH_TOP_K"], "8")

    def test_retrieval_profile_balanced_maps_tuning(self) -> None:
        manifest = ProjectManifest(
            project_id="demo",
            retrieval={"profile": "balanced"},
        )
        updates = manifest_to_env_updates(manifest)
        self.assertEqual(updates["VECTOR_FETCH_PER_QUERY"], "8")
        self.assertEqual(updates["RERANK_POOL_MULTIPLIER"], "5")
        self.assertEqual(updates["RETRIEVAL_PRESET"], "recommended")


if __name__ == "__main__":
    unittest.main()
