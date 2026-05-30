#!/bin/bash
# Colocated API + MCP gateway (one model load). Used by compose profile "single".
set -eu

uvicorn api.main:app --host 0.0.0.0 --port 8000 &
API_PID=$!

export MCP_TRANSPORT=streamable-http
export MCP_HOST=0.0.0.0
export MCP_PORT=8081
python -m services.mcp_gateway &
MCP_PID=$!

trap 'kill "$API_PID" "$MCP_PID" 2>/dev/null || true' INT TERM

wait -n "$API_PID" "$MCP_PID"
EXIT=$?
kill "$API_PID" "$MCP_PID" 2>/dev/null || true
exit "$EXIT"
