"""In-memory mock that dramatizes the two-identity boundary. No workspace needed.

USER auth: `call_mcp` checks the per-user grant matrix the way UC EXECUTE grants
would gate the real MCP service, and returns a canned tool response for granted
servers / a denial for ungranted ones.

APP auth: `remember` / `recent_memory` write to a single shared store the way the
service principal writes Lakebase. `user_cannot_read_memory` proves end users are
denied on Lakebase entirely.
"""
from __future__ import annotations

import threading
from datetime import datetime
from itertools import count

from models import Identity, MCPServer, MemoryRecord, ToolResult
from servers import SERVERS, granted_servers


class MockBackend:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ids = count(1)
        self._memory: list[MemoryRecord] = []

    # --- USER authorization (on-behalf-of-user) -------------------------
    def list_allowed_servers(self, user_token: str | None, username: str) -> list[MCPServer]:
        return [SERVERS[k] for k in sorted(granted_servers(username))]

    def call_mcp(self, user_token: str | None, username: str, server: str, query: str) -> ToolResult:
        # UC EXECUTE enforcement (simulated): deny servers the user isn't granted.
        if server not in granted_servers(username):
            return ToolResult(
                server=server,
                query=query,
                output="",
                allowed=False,
                error=(
                    f"PERMISSION_DENIED: user '{username}' has no EXECUTE grant on "
                    f"MCP service '{server}'. (In prod, Unity Catalog blocks this "
                    f"call — the app never reaches the backend.)"
                ),
            )
        # Canned, server-appropriate response so the demo is self-contained.
        if server == "deepwiki":
            output = f"[DeepWiki] Docs answer for: '{query}'. See the repo's README + module map."
        elif server == "alphavantage":
            output = f"[Alpha Vantage] Latest quote for '{query}': $XXX.XX (delayed, demo data)."
        else:
            output = f"[{server}] response for '{query}'."
        return ToolResult(server=server, query=query, output=output, allowed=True)

    # --- APP authorization (service principal) --------------------------
    def remember(self, record: MemoryRecord) -> MemoryRecord:
        with self._lock:
            record = record.model_copy(update={"id": f"m{next(self._ids)}"})
            self._memory.append(record)
            return record

    def recent_memory(self, limit: int = 50) -> list[MemoryRecord]:
        with self._lock:
            return list(reversed(self._memory[-limit:]))

    def user_cannot_read_memory(self, user_token: str | None, username: str) -> str:
        # End users have NO grant on Lakebase. Attempting to read as the user
        # fails closed — memory is service-principal-only.
        raise PermissionError(
            f"PERMISSION_DENIED: user '{username}' cannot connect to Lakebase memory. "
            f"Only the app's service principal holds that grant."
        )
