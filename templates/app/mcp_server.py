"""
Deprecated template — SmartD integrators use the HTTP MCP gateway.

See docs/DEV.md and Connection details in Nexus RAG Platform for org-scoped MCP URL.
"""

from __future__ import annotations

import sys

print("stdio MCP template is deprecated; use services.mcp_gateway (HTTP).", file=sys.stderr)
sys.exit(1)
