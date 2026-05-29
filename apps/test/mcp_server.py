"""
Deprecated — SmartD uses the HTTP MCP gateway, not per-app stdio servers.

  python app.py dev
  python -m services.mcp_gateway

Point Cursor at http://127.0.0.1:8081/mcp and pass org_id on each tool call.
"""

from __future__ import annotations

import sys

print(
    "Per-app stdio MCP is not supported for SmartD.\n"
    "Start the HTTP gateway:\n"
    "  python app.py dev\n"
    "  python -m services.mcp_gateway\n"
    "Configure Cursor with the org connection snippet (HTTP URL + X-API-Key).",
    file=sys.stderr,
)
sys.exit(1)
