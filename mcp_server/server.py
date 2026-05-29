"""
Deprecated stdio entrypoint — use the HTTP MCP gateway instead.

  python -m services.mcp_gateway
  python app.py dev
"""

from __future__ import annotations

import sys

print(
    "stdio MCP was removed. Start the HTTP gateway:\n"
    "  python app.py dev\n"
    "  python -m services.mcp_gateway\n"
    "Then point Cursor at http://127.0.0.1:8081/mcp",
    file=sys.stderr,
)
sys.exit(1)
