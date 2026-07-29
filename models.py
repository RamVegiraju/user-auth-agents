"""Shared data models for the MCP-governance + Lakebase-memory demo.

Two-identity model (Databricks Apps app authorization):
  - USER (on-behalf-of): each end user may only call the MCP server(s) they are
    granted EXECUTE on. Enforced by Unity Catalog via the user's OBO token.
  - APP  (service principal): writes every chat interaction to Lakebase memory.
    End users have NO grant on Lakebase and cannot read memory.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class Identity(str, Enum):
    USER = "user"  # on-behalf-of-user (OBO) — UC enforces the user's own grants
    APP = "app"    # service principal — shared/background work


class MCPServer(BaseModel):
    """An external MCP server registered as a UC connection + MCP service."""

    key: str                      # short id used in grants / UI
    display_name: str
    category: str
    description: str
    # In prod this is the governed MCP service URL; UC EXECUTE gates access.
    service_url: str = ""


class ToolResult(BaseModel):
    """Result of a single MCP tool call made AS THE USER."""

    server: str
    query: str
    output: str
    allowed: bool = True
    error: str = ""


class MemoryRecord(BaseModel):
    """One interaction persisted to Lakebase memory BY THE SERVICE PRINCIPAL.

    `actor` records which end user drove the turn; `written_by` is always APP.
    """

    id: str
    thread_id: str
    actor: str
    written_by: Identity = Identity.APP
    server: str
    query: str
    response: str
    created_at: datetime = Field(default_factory=lambda: datetime.utcnow())
