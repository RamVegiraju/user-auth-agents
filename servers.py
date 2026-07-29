"""MCP server catalog + the per-user grant matrix.

In a real workspace, the grant matrix does NOT live here — it's UC EXECUTE
grants on each MCP service. This module is the single source of truth for the
MOCK backend, and doubles as documentation of what setup.sql must grant.
"""
from __future__ import annotations

from models import MCPServer

# Two public remote MCP servers from mcpservers.org.
SERVERS: dict[str, MCPServer] = {
    "deepwiki": MCPServer(
        key="deepwiki",
        display_name="DeepWiki (Devin)",
        category="Development",
        description="AI-powered codebase / docs Q&A over public repos. Remote, no-auth.",
        service_url="https://mcp.deepwiki.com/mcp",
    ),
    "alphavantage": MCPServer(
        key="alphavantage",
        display_name="Alpha Vantage",
        category="Finance",
        description="Stocks, ETFs, forex and crypto market data.",
        service_url="https://mcp.alphavantage.co/mcp",
    ),
}

# Per-user UC EXECUTE grants (mock enforcement).
#   alice -> dev docs only
#   bob   -> finance only
#   carol -> both (power user)
GRANTS: dict[str, set[str]] = {
    "alice": {"deepwiki"},
    "bob": {"alphavantage"},
    "carol": {"deepwiki", "alphavantage"},
}


def granted_servers(username: str) -> set[str]:
    return GRANTS.get(username, set())
