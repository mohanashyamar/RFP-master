"""
Thin entrypoint — delegates to apps/rfp reference MCP server.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.rfp.mcp_server import run

if __name__ == "__main__":
    run()
