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

# External MCP server = its UC HTTP connection NAME. The databricks-mcp SDK
# expects the URL form <host>/api/2.0/mcp/external/<connection-name>; it treats
# other paths (e.g. /ai-gateway/mcp-services/...) as unmanaged and fails auth.
MCP_CONNECTION = os.getenv("MCP_CONNECTION", "mslearn_conn")


def _mcp_url(host: str) -> str:
    return f"{host.rstrip('/')}/api/2.0/mcp/external/{MCP_CONNECTION}"


# When true (local dev only), allow falling back to profile creds if no user
# token is present. NEVER enable this when deployed — it would let the app's
# service principal call MCP and defeat the whole user-vs-app demonstration.
ALLOW_LOCAL_IDENTITY_FALLBACK = os.getenv("ALLOW_LOCAL_IDENTITY_FALLBACK", "false").lower() == "true"


def build_user_workspace_client(user_token: str | None) -> WorkspaceClient:
    """WorkspaceClient acting AS THE USER (their forwarded OBO token).

    Deployed: `user_token` is the x-forwarded-access-token. UC then enforces the
    user's own EXECUTE grant when the MCP tool is called.

    There is deliberately NO service-principal fallback: the MCP service is
    granted to users only, so the tool call must be authorized by the user's
    identity. If no token is present we fail closed (unless the explicit local
    dev fallback is enabled).
    """
    host = os.getenv("DATABRICKS_HOST") or WorkspaceClient().config.host
    if user_token:
        return WorkspaceClient(host=host, token=user_token, auth_type="pat")
    if ALLOW_LOCAL_IDENTITY_FALLBACK:
        return WorkspaceClient()  # local dev only — your own identity, not the SP
    raise PermissionError(
        "user authorization is required to search documentation: no forwarded "
        "user token is present. Enable user authorization on the app and add the "
        "'mcp.external' scope. (The app service principal is intentionally NOT "
        "granted on the MCP service.)"
    )


def make_mcp_tool(user_token: str | None):
    """A LangChain tool that lazily calls the governed MCP service AS THE USER.

    Nothing connects to Databricks until the model actually decides to search
    docs. Building the agent — and answering questions that don't need docs —
    requires no MCP connection and no MCP scope. Auth/permission problems are
    returned as tool output so the turn degrades gracefully instead of crashing.
    """

    @tool
    def search_docs(query: str) -> str:
        """Search official Microsoft/Azure documentation for grounded facts.

        Use ONLY when the question needs authoritative product/technical
        documentation (e.g. how a Databricks/Azure feature works). Do NOT use it
        for general knowledge, opinions, math, or casual conversation.
        """
        try:
            user_client = build_user_workspace_client(user_token)  # acts AS THE USER
            url = _mcp_url(user_client.config.host)
            print(f"[search_docs] calling MCP service at {url}", flush=True)
            mcp = DatabricksMCPClient(server_url=url, workspace_client=user_client)
            tools = mcp.list_tools()  # discover the exposed tool, lazily
            primary = tools[0].name if tools else "microsoft_docs_search"
            result = mcp.call_tool(primary, {"query": query})
            print(f"[search_docs] OK via '{primary}'", flush=True)
            return "".join(getattr(c, "text", "") for c in result.content) or "(no result)"
        except PermissionError as e:
            print(f"[search_docs] PermissionError: {e}", flush=True)
            return f"Documentation search unavailable: {e}"
        except Exception as e:
            import traceback

            print(f"[search_docs] ERROR: {type(e).__name__}: {e}", flush=True)
            traceback.print_exc()
            return f"Documentation search failed: {type(e).__name__}: {e}"

    return search_docs


def build_agent(user_token: str | None, checkpointer=None):
    """Create the ReAct agent. No MCP connection is made here — the tool binds
    the user token lazily and only connects when invoked. `checkpointer`
    (Lakebase, SP-owned) is optional.
    """
    mcp_tool = make_mcp_tool(user_token)
    llm = ChatDatabricks(endpoint=MODEL_ENDPOINT)
    agent = create_react_agent(
        llm,
        tools=[mcp_tool],
        checkpointer=checkpointer,
        prompt=(
            "You are a helpful assistant. Answer from your own knowledge by "
            "default. Only call the search_docs tool when the question needs "
            "authoritative Microsoft/Azure/Databricks product documentation to "
            "answer accurately. Be concise."
        ),
    )
    return agent, "search_docs"
