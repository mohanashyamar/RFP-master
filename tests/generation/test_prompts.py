"""Tests for prompt template rendering."""

from __future__ import annotations

import unittest

from local_rag.generation.prompts import build_user_message, render_template


class TestPrompts(unittest.TestCase):
    def test_render_template_substitutes_variables(self) -> None:
        out = render_template("Hello {{name}}, q={{question}}", {"name": "World", "question": "Q?"})
        self.assertEqual(out, "Hello World, q=Q?")

    def test_render_template_leaves_unknown_placeholders(self) -> None:
        out = render_template("{{missing}}", {})
        self.assertEqual(out, "{{missing}}")

    def test_build_user_message_maps_context_aliases(self) -> None:
        out = build_user_message(
            user_template="{{context}} | {{retrieved_context}} | {{question}}",
            question="What is X?",
            context="<xml/>",
        )
        self.assertIn("<xml/>", out)
        self.assertIn("What is X?", out)


if __name__ == "__main__":
    unittest.main()
