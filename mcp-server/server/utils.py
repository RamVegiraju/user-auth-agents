"""Auth helpers for the MCP server app.

The whole point of hosting the MCP server as its own Databricks App with USER
authorization enabled: when the agent calls us with the end user's forwarded
token, we build a WorkspaceClient AS THAT USER and query Unity Catalog on their
behalf. UC's row filter then returns only the caller's own rows.
"""
import contextvars
import os

from databricks.sdk import WorkspaceClient

# Captured per-request by middleware in app.py.
header_store = contextvars.ContextVar("header_store")


def get_user_authenticated_workspace_client() -> WorkspaceClient:
    """WorkspaceClient acting AS THE CALLING USER (OBO).

    Deployed: use the forwarded x-forwarded-access-token so UC enforces the
    caller's own permissions. Locally: fall back to default profile creds.
    """
    is_databricks_app = "DATABRICKS_APP_NAME" in os.environ
    if not is_databricks_app:
        return WorkspaceClient()

    headers = header_store.get({})
    token = headers.get("x-forwarded-access-token")
    if not token:
        raise ValueError(
            "No x-forwarded-access-token. This MCP server must have user "
            "authorization enabled so it can act on behalf of the caller."
        )
    return WorkspaceClient(token=token, auth_type="pat")
