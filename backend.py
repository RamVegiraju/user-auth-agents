"""Backend interface + toggle, split along the identity boundary.

USER-auth surface (needs the caller's OBO token):
  - list_allowed_servers(user_token, username)  -> which MCP servers UC lets them reach
  - call_mcp(user_token, username, server, query) -> call a tool AS THE USER

APP-auth surface (service principal only; users have no access):
  - remember(record)                 -> write interaction to Lakebase memory
  - recent_memory(limit)             -> read memory (SP-only view)
  - user_cannot_read_memory(username)-> demonstrate users are DENIED on Lakebase

Flip USE_MOCK_BACKEND=false to run the same UI against a real workspace.
"""
from __future__ import annotations

import os
from typing import Protocol

from models import MCPServer, MemoryRecord, ToolResult


class Backend(Protocol):
    # --- USER authorization (on-behalf-of-user) -------------------------
    def list_allowed_servers(self, user_token: str | None, username: str) -> list[MCPServer]:
        """MCP servers this user has UC EXECUTE on — nobody else's."""
        ...

    def call_mcp(self, user_token: str | None, username: str, server: str, query: str) -> ToolResult:
        """Call an MCP tool AS THE USER; UC denies ungranted servers."""
        ...

    # --- APP authorization (service principal) --------------------------
    def remember(self, record: MemoryRecord) -> MemoryRecord:
        """Persist an interaction to Lakebase memory as the service principal."""
        ...

    def recent_memory(self, limit: int = 50) -> list[MemoryRecord]:
        """Read recent memory (service principal view — spans all users)."""
        ...

    def user_cannot_read_memory(self, user_token: str | None, username: str) -> str:
        """Attempt a memory read AS THE USER; must be denied (no Lakebase grant)."""
        ...


def get_backend() -> Backend:
    if os.getenv("USE_MOCK_BACKEND", "true").lower() == "true":
        from backend_mock import MockBackend

        return MockBackend()
    from backend_real import RealBackend

    return RealBackend()
