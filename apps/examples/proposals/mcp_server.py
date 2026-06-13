"""
Deprecated proposals vertical stdio MCP — use the HTTP multi-tenant gateway instead.

  python app.py dev
  python -m services.mcp_gateway

Connect agents to http://127.0.0.1:8081/mcp with org_id on each tool call.
"""

from __future__ import annotations

import sys

if __name__ == "__main__":
    print(
        "stdio MCP was removed. Start the HTTP gateway:\n"
        "  python app.py dev\n"
        "  python -m services.mcp_gateway\n"
        "Then point Cursor at http://127.0.0.1:8081/mcp",
        file=sys.stderr,
    )
    sys.exit(1)
