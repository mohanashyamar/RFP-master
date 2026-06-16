"""Register MCP admin tool groups on the gateway FastMCP instance."""

from __future__ import annotations

import threading
from typing import Any

from services.mcp_gateway.tools import (
    api_keys,
    audit_retention,
    connectors,
    ingest_ops,
    members,
    models,
    org_lifecycle,
    prompt_config,
    rate_limits,
    retrieval_config,
    security_sso,
    telemetry,
    vector_db,
    webhooks,
)


def register_admin_tools(mcp: Any, *, startup_done: threading.Event) -> None:
    members.register(mcp, startup_done=startup_done)
    api_keys.register(mcp, startup_done=startup_done)
    security_sso.register(mcp, startup_done=startup_done)
    vector_db.register(mcp, startup_done=startup_done)
    ingest_ops.register(mcp, startup_done=startup_done)
    retrieval_config.register(mcp, startup_done=startup_done)
    models.register(mcp, startup_done=startup_done)
    org_lifecycle.register(mcp, startup_done=startup_done)
    rate_limits.register(mcp, startup_done=startup_done)
    webhooks.register(mcp, startup_done=startup_done)
    telemetry.register(mcp, startup_done=startup_done)
    audit_retention.register(mcp, startup_done=startup_done)
    prompt_config.register(mcp, startup_done=startup_done)
    connectors.register(mcp, startup_done=startup_done)
