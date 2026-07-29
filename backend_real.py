"""Real Databricks backend — the two-identity model, for real.

USER auth  -> databricks-mcp DatabricksMCPClient(access_token=<user OBO token>)
              Unity Catalog enforces the user's EXECUTE grant on each MCP
              service. Ungranted servers are rejected by UC, not by app code.
APP  auth  -> psycopg connection to Lakebase using an OAuth token minted for the
              app's SERVICE PRINCIPAL. Memory is written/read as the app.
              End users hold no Lakebase grant, so they cannot connect at all.

Env vars (set via app.yaml `valueFrom` / resources, or locally):
  DATABRICKS_WAREHOUSE_ID    - unused here but kept for parity
  LAKEBASE_INSTANCE_NAME     - Lakebase (PostgreSQL) instance
  LAKEBASE_DATABASE_NAME     - database (defaults to 'databricks_postgres')
  APP_MCP_SERVICE_PREFIX     - UC path prefix for MCP services, e.g.
                               main.mcp_demo  -> services main.mcp_demo.<key>
Host + DATABRICKS_CLIENT_ID/SECRET are auto-injected when deployed.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime

from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config

from models import Identity, MCPServer, MemoryRecord, ToolResult
from servers import SERVERS

_cfg = Config()  # SP credentials + host, auto-detected when deployed


def _mcp_service_name(server_key: str) -> str:
    prefix = os.getenv("APP_MCP_SERVICE_PREFIX", "main.mcp_demo")
    return f"{prefix}.{server_key}"


class RealBackend:
    # ================================================================
    # USER authorization (on-behalf-of-user)
    # ================================================================
    def list_allowed_servers(self, user_token: str | None, username: str) -> list[MCPServer]:
        """Probe each known MCP service AS THE USER; keep the ones UC permits.

        UC EXECUTE grants are the source of truth — we don't keep a local grant
        list. A server the user lacks EXECUTE on raises and is filtered out.
        """
        if not user_token:
            raise PermissionError(
                "User authorization required: no x-forwarded-access-token. "
                "Enable user auth + add the MCP/`sql` scopes on the app."
            )
        from databricks_mcp import DatabricksMCPClient

        allowed: list[MCPServer] = []
        for key, server in SERVERS.items():
            try:
                client = DatabricksMCPClient(
                    server_url=self._service_url(server),
                    access_token=user_token,  # act AS THE USER
                )
                client.list_tools()  # UC checks EXECUTE here
                allowed.append(server)
            except Exception:
                # No EXECUTE grant for this user -> not visible to them.
                continue
        return allowed

    def call_mcp(self, user_token: str | None, username: str, server: str, query: str) -> ToolResult:
        if not user_token:
            return ToolResult(server=server, query=query, output="", allowed=False,
                              error="No user token; user authorization not available.")
        from databricks_mcp import DatabricksMCPClient

        srv = SERVERS[server]
        try:
            client = DatabricksMCPClient(
                server_url=self._service_url(srv),
                access_token=user_token,  # act AS THE USER — UC gates the call
            )
            tools = client.list_tools()
            tool_name = tools[0].name if tools else "search"
            result = client.call_tool(tool_name, {"query": query})
            return ToolResult(server=server, query=query, output=str(result), allowed=True)
        except Exception as e:
            # UC denial (or any backend error) surfaces here — fail closed.
            return ToolResult(server=server, query=query, output="", allowed=False,
                              error=f"PERMISSION_DENIED or error calling '{server}': {e}")

    def _service_url(self, server: MCPServer) -> str:
        # Prefer the governed UC MCP service; fall back to the raw URL.
        base = _cfg.host or ""
        return f"{base}/api/2.0/mcp/services/{_mcp_service_name(server.key)}"

    # ================================================================
    # APP authorization (service principal) — Lakebase memory
    # ================================================================
    def _lakebase_conn(self):
        """psycopg connection to Lakebase using the SERVICE PRINCIPAL's token."""
        import psycopg

        instance_name = os.environ["LAKEBASE_INSTANCE_NAME"]
        dbname = os.getenv("LAKEBASE_DATABASE_NAME", "databricks_postgres")

        w = WorkspaceClient()  # uses SP credentials from Config
        instance = w.database.get_database_instance(name=instance_name)
        cred = w.database.generate_database_credential(
            request_id=str(uuid.uuid4()), instance_names=[instance_name]
        )
        user = _cfg.client_id or os.getenv("DATABRICKS_CLIENT_ID", "")  # SP identity
        conn_str = (
            f"host={instance.read_write_dns} dbname={dbname} user={user} "
            f"password={cred.token} sslmode=require"
        )
        return psycopg.connect(conn_str)

    def remember(self, record: MemoryRecord) -> MemoryRecord:
        with self._lakebase_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO app_memory.interactions "
                "(thread_id, actor, written_by, server, query, response, created_at) "
                "VALUES (%s, %s, 'app', %s, %s, %s, %s) RETURNING id",
                [record.thread_id, record.actor, record.server, record.query,
                 record.response, record.created_at],
            )
            new_id = cur.fetchone()[0]
            conn.commit()
            return record.model_copy(update={"id": str(new_id)})

    def recent_memory(self, limit: int = 50) -> list[MemoryRecord]:
        with self._lakebase_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, thread_id, actor, server, query, response, created_at "
                "FROM app_memory.interactions ORDER BY created_at DESC LIMIT %s",
                [limit],
            )
            return [
                MemoryRecord(
                    id=str(r[0]), thread_id=r[1], actor=r[2], written_by=Identity.APP,
                    server=r[3], query=r[4], response=r[5], created_at=r[6],
                )
                for r in cur.fetchall()
            ]

    def user_cannot_read_memory(self, user_token: str | None, username: str) -> str:
        """There is no user-token path to Lakebase — memory is SP-only.

        We never attempt to connect with a user token because Lakebase auth uses
        the SP's minted credential; end users simply have no route in. This
        method exists to make that explicit in the UI.
        """
        raise PermissionError(
            f"user '{username}' has no Lakebase grant; memory is accessible only "
            f"to the app's service principal."
        )
