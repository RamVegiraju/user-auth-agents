"""Lakebase-backed conversation memory — the APP-authorization (SP) half.

The checkpointer connects to Lakebase using the app's SERVICE PRINCIPAL (via
WorkspaceClient / injected DATABRICKS_CLIENT_ID+SECRET when deployed). Every
turn of every user's chat is persisted here. End users hold no Lakebase grant,
so they cannot read this store — that's the boundary this demo showcases.

databricks-langchain's CheckpointSaver manages the connection pool, the OAuth
token refresh (Lakebase tokens expire hourly), and table creation.
"""
from __future__ import annotations

import os

from databricks.sdk import WorkspaceClient
from databricks_langchain import CheckpointSaver

LAKEBASE_INSTANCE = os.getenv("LAKEBASE_INSTANCE_NAME", "user-auth-agents-db")
MEMORY_SCHEMA = os.getenv("LAKEBASE_MEMORY_SCHEMA", "app_memory")


def open_checkpointer() -> CheckpointSaver:
    """Return an initialized CheckpointSaver bound to Lakebase as the SP.

    Use as a context manager: `with open_checkpointer() as cp: ...`.
    Deployed, WorkspaceClient() picks up the app service principal creds.
    """
    sp_client = WorkspaceClient()  # app service principal when deployed
    cp = CheckpointSaver(
        instance_name=LAKEBASE_INSTANCE,
        workspace_client=sp_client,
        schema=MEMORY_SCHEMA,
    )
    return cp
