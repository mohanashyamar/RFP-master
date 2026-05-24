"""Tests for design compiler generation + variant_mode mapping."""

from __future__ import annotations

import unittest

from local_rag.design.compiler import _generator_to_manifest, _model_block_to_slice
from local_rag.design.schema import LibraryDesign
from local_rag.project.manifest import ProjectManifest


class TestCompilerGeneration(unittest.TestCase):
    def test_generator_to_manifest(self) -> None:
        raw = _generator_to_manifest({
            "enabled": True,
            "model": "gpt-4o",
            "temperature": 0.3,
            "prompts": {"answer_system": "Hi", "user_template": "{{question}}"},
        })
        self.assertTrue(raw["enabled"])
        self.assertEqual(raw["model"], "gpt-4o")
        self.assertEqual(raw["prompts"]["answer_system"], "Hi")

    def test_retrieve_variant_mode_in_slice(self) -> None:
        slice_data = _model_block_to_slice(
            {"model_id": "m", "source": "offline_catalog"},
            {"model_id": "r", "source": "offline_catalog"},
            None,
            {"variant_mode": "hyde"},
        )
        self.assertEqual(slice_data["retrieval"]["variant_mode"], "hyde")

    def test_invalid_variant_mode_falls_back_to_smart(self) -> None:
        slice_data = _model_block_to_slice(
            {"model_id": "m"},
            {"model_id": "r"},
            None,
            {"variant_mode": "invalid"},
        )
        self.assertEqual(slice_data["retrieval"]["variant_mode"], "smart")

    def test_retrieve_mode_and_threshold_in_slice(self) -> None:
        slice_data = _model_block_to_slice(
            {"model_id": "m", "source": "offline_catalog"},
            {"model_id": "r", "source": "offline_catalog"},
            None,
            {"mode": "bm25", "top_k": 8, "confidence_threshold": 0.55},
        )
        self.assertEqual(slice_data["retrieval"]["mode"], "bm25")
        self.assertEqual(slice_data["retrieval"]["top_k"], 8)
        self.assertEqual(slice_data["retrieval"]["confidence_threshold"], 0.55)


if __name__ == "__main__":
    unittest.main()
