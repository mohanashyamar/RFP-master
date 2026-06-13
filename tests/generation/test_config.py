"""Tests for generation config from manifest."""

from __future__ import annotations

import unittest

from local_rag.generation.config import generation_from_manifest, validate_generation_config


class TestGenerationConfig(unittest.TestCase):
    def test_defaults_when_missing(self) -> None:
        cfg = generation_from_manifest({})
        self.assertFalse(cfg.enabled)
        self.assertEqual(cfg.context_profile, "default")

    def test_parses_manifest_slice(self) -> None:
        cfg = generation_from_manifest({
            "generation": {
                "enabled": True,
                "model": "gpt-4o",
                "temperature": 0.5,
                "prompts": {
                    "answer_system": "Be helpful.",
                    "user_template": "{{question}}",
                },
            },
        })
        self.assertTrue(cfg.enabled)
        self.assertEqual(cfg.model, "gpt-4o")
        self.assertEqual(cfg.temperature, 0.5)
        self.assertEqual(cfg.answer_system, "Be helpful.")

    def test_builtin_template_fills_system_when_enabled(self) -> None:
        cfg = generation_from_manifest({"generation": {"enabled": True}})
        self.assertTrue(cfg.answer_system.strip())
        errors = validate_generation_config(cfg)
        self.assertEqual(errors, [])

    def test_validate_skips_when_disabled(self) -> None:
        cfg = generation_from_manifest({"generation": {"enabled": False}})
        self.assertEqual(validate_generation_config(cfg), [])

    def test_generation_from_manifest_logs_validation_warnings(self) -> None:
        import logging

        with self.assertLogs("smartd", level=logging.WARNING) as captured:
            generation_from_manifest({
                "generation": {
                    "enabled": True,
                    "context_profile": "not-a-real-profile",
                    "prompts": {
                        "answer_system": "",
                        "user_template": "{{question}}",
                    },
                },
            })
        self.assertTrue(
            any("[generation]" in line for line in captured.output),
            msg=captured.output,
        )


if __name__ == "__main__":
    unittest.main()
