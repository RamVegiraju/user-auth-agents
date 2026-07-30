"""The chatbot agent: a single LangGraph ReAct agent with one MCP tool.

The two-identity boundary lives here:

  👤 USER auth  — the MCP tool is called through a DatabricksMCPClient built from
     the *user's* identity (their forwarded OBO token when deployed). Unity
     Catalog enforces the user's EXECUTE grant on the MCP service.

  🤖 APP auth   — conversation memory is persisted with databricks-langchain's
     CheckpointSaver, which connects to Lakebase using the app's SERVICE
     PRINCIPAL. End users have no Lakebase grant, so they cannot read memory.

Model: Databricks-hosted Claude via the Foundation Model API / AI Gateway.
"""
from __future__ import annotations

import os

from databricks.sdk import WorkspaceClient
from databricks_langchain import ChatDatabricks
from databricks_mcp import DatabricksMCPClient
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

# Latest Databricks-hosted Claude (verified READY in-workspace).
MODEL_ENDPOINT = os.getenv("LLM_ENDPOINT", "databricks-claude-opus-5")

# Governed MCP service: <catalog>.<schema>.<service>
MCP_SERVICE = os.getenv("MCP_SERVICE", "ram_artifacts.mcp_demo.mslearn")


def _mcp_url(host: str) -> str:
    return f"{host.rstrip('/')}/ai-gateway/mcp-services/{MCP_SERVICE}"


def build_user_workspace_client(user_token: str | None) -> WorkspaceClient:
    """WorkspaceClient acting AS THE USER (their forwarded OBO token).

    Deployed: `user_token` is the x-forwarded-access-token. UC then enforces the
    user's own EXECUTE grant when the MCP tool is called.
    """
    host = os.getenv("DATABRICKS_HOST") or WorkspaceClient().config.host
    if user_token:
        return WorkspaceClient(host=host, token=user_token, auth_type="pat")
    # Local/dev fallback: default profile credentials (still a real identity).
    return WorkspaceClient()


def make_mcp_tool(user_client: WorkspaceClient):
    """Wrap the governed MCP service as a LangChain tool called AS THE USER."""
    url = _mcp_url(user_client.config.host)
    mcp = DatabricksMCPClient(server_url=url, workspace_client=user_client)
    # Discover the tool exposed by the service (e.g. microsoft_docs_search).
    tools = mcp.list_tools()
    primary = tools[0].name if tools else "microsoft_docs_search"

    @tool
    def search_docs(query: str) -> str:
        """Search official documentation for the answer to a question.

        Runs against the governed MCP service using the current user's identity;
        Unity Catalog authorizes the call.
        """
        result = mcp.call_tool(primary, {"query": query})
        return "".join(getattr(c, "text", "") for c in result.content) or "(no result)"

    return search_docs, primary


def build_agent(user_token: str | None, checkpointer=None):
    """Create the ReAct agent. `checkpointer` (Lakebase, SP-owned) is optional."""
    user_client = build_user_workspace_client(user_token)
    mcp_tool, tool_name = make_mcp_tool(user_client)
    llm = ChatDatabricks(endpoint=MODEL_ENDPOINT)
    agent = create_react_agent(
        llm,
        tools=[mcp_tool],
        checkpointer=checkpointer,
        prompt=(
            "You are a helpful assistant. Use the search_docs tool to ground "
            "answers in official documentation. Be concise."
        ),
    )
    return agent, tool_name
