"""The chatbot agent: a single LangGraph ReAct agent with one MCP tool.

The two-identity boundary lives here:

  👤 USER auth  — the MCP tools are called on our custom MCP server App by
     forwarding the *user's* OBO token as an HTTP Bearer. That app has user
     authorization enabled, so its tools run as the user (OBO).

  🤖 APP auth   — conversation memory is persisted with databricks-langchain's
     CheckpointSaver, which connects to Lakebase using the app's SERVICE
     PRINCIPAL. End users have no Lakebase grant, so they cannot read memory.

Model: Databricks-hosted Claude via the Foundation Model API / AI Gateway.
"""
from __future__ import annotations

import os

from databricks.sdk import WorkspaceClient
from databricks_langchain import ChatDatabricks
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

# Latest Databricks-hosted Claude (verified READY in-workspace).
MODEL_ENDPOINT = os.getenv("LLM_ENDPOINT", "databricks-claude-opus-5")

# Our custom MCP server is hosted as its OWN Databricks App. We call it at that
# app's /mcp endpoint. Access is gated by CAN_USE on that app, and because the
# MCP app has user authorization enabled, our forwarded user token flows through
# so its tools act AS THE USER (UC row filter returns only the user's rows).
MCP_APP_URL = os.getenv(
    "MCP_APP_URL",
    "https://agent-user-auth-mcp-984752964297111.11.azure.databricksapps.com/mcp",
)


# When true (local dev only), allow falling back to profile creds if no user
# token is present. NEVER enable this when deployed — it would let the app's
# service principal call MCP and defeat the whole user-vs-app demonstration.
ALLOW_LOCAL_IDENTITY_FALLBACK = os.getenv("ALLOW_LOCAL_IDENTITY_FALLBACK", "false").lower() == "true"


def _resolve_user_token(user_token: str | None) -> str:
    """The bearer token to present to the MCP app — the caller's OBO token.

    Fails closed if absent (no SP fallback), unless the local-dev flag lets us
    mint the developer's own token for testing.
    """
    if user_token:
        return user_token
    if ALLOW_LOCAL_IDENTITY_FALLBACK:
        # Local dev only: use the developer's own OAuth token (their identity).
        return WorkspaceClient().config.oauth_token().access_token
    raise PermissionError(
        "user authorization is required: no forwarded user token is present. "
        "Enable user authorization on the app and add the 'mcp' scope."
    )


def _call_mcp(user_token: str | None, tool_name: str, args: dict) -> str:
    """Call a tool on our App-hosted MCP server AS THE USER, and return text.

    We call the MCP endpoint directly with the user's OAuth bearer token. (We
    bypass DatabricksMCPClient here because it rejects a token presented as a
    PAT for *.databricksapps.com URLs; the forwarded OBO token is an OAuth token
    and works as a Bearer header.)
    """
    import asyncio

    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    token = _resolve_user_token(user_token)
    print(f"[mcp] calling {tool_name} at {MCP_APP_URL}", flush=True)

    async def _run():
        headers = {"Authorization": f"Bearer {token}"}
        async with streamablehttp_client(url=MCP_APP_URL, headers=headers) as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                res = await session.call_tool(tool_name, args)
                return "".join(getattr(c, "text", "") for c in res.content) or "(no result)"

    out = asyncio.run(_run())
    print(f"[mcp] {tool_name} OK", flush=True)
    return out


def make_mcp_tool(user_token: str | None):
    """LangChain tools that lazily call our App-hosted MCP server AS THE USER.

    Nothing connects until the model actually decides to use a tool, so building
    the agent — and answering questions that don't need it — needs no MCP call.
    Auth/permission problems are returned as tool output, not raised, so the turn
    degrades gracefully.
    """

    @tool
    def my_briefing() -> str:
        """Get a short personalized briefing / task list for the current user.

        Use when the user asks for "my briefing", "my tasks", or "what's on my
        plate". The result is scoped to the logged-in user via the MCP server's
        on-behalf-of authorization.
        """
        try:
            return _call_mcp(user_token, "my_briefing", {})
        except PermissionError as e:
            return f"Briefing unavailable: {e}"
        except Exception as e:
            import traceback

            print(f"[mcp] my_briefing ERROR: {type(e).__name__}: {e}", flush=True)
            traceback.print_exc()
            return f"Briefing failed: {type(e).__name__}: {e}"

    @tool
    def whoami() -> str:
        """Report which identity the tools act as (the logged-in user, via the
        MCP server's on-behalf-of authorization). Use when the user asks who they
        are, or 'who am I acting as'.
        """
        try:
            return _call_mcp(user_token, "whoami", {})
        except PermissionError as e:
            return f"Identity check unavailable: {e}"
        except Exception as e:
            return f"Identity check failed: {type(e).__name__}: {e}"

    return [my_briefing, whoami]


def build_agent(user_token: str | None, checkpointer=None):
    """Create the ReAct agent. No MCP connection is made here — the tools bind
    the user token lazily and only connect when invoked. `checkpointer`
    (Lakebase, SP-owned) is optional.
    """
    mcp_tools = make_mcp_tool(user_token)
    llm = ChatDatabricks(endpoint=MODEL_ENDPOINT)
    agent = create_react_agent(
        llm,
        tools=mcp_tools,
        checkpointer=checkpointer,
        prompt=(
            "You are a helpful assistant. Answer from your own knowledge by "
            "default. Use my_briefing when the user asks about their tasks or "
            "briefing, and whoami when they ask which identity they are acting "
            "as. Be concise."
        ),
    )
    return agent, "mcp"
