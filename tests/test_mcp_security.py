"""Tests for MCP local-inference startup guard."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from local_rag.inference.mcp_security import assert_mcp_local_inference_stack, mcp_require_local_inference_enabled


class TestMcpSecurity(unittest.TestCase):
    def test_require_local_default_true(self) -> None:
        with patch(
            "local_rag.core.config_builder.resolve_config_attr",
            return_value=True,
        ):
            self.assertTrue(mcp_require_local_inference_enabled())

    def test_assert_mcp_local_stack_is_noop(self) -> None:
        assert_mcp_local_inference_stack()


if __name__ == "__main__":
    unittest.main()
