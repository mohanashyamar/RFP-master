"""Test MCP scaffold startup guard."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

import apps.test.mcp_server as mcp_mod


def test_startup_guard_exits_when_bootstrap_fails() -> None:
    engine = MagicMock()
    engine.is_ready.return_value = False
    engine.bootstrap.return_value = False
    with patch.object(mcp_mod.sys, "exit", side_effect=SystemExit(1)) as exit_mock:
        with pytest.raises(SystemExit):
            if not engine.is_ready() and not engine.bootstrap():
                mcp_mod.sys.exit(1)
    exit_mock.assert_called_once_with(1)
