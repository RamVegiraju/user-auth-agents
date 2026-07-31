"""MCP tools exposed by this server.

Both tools act AS THE CALLING USER (OBO) — no external scopes or resources
needed. They read the caller's identity from the forwarded token, so each user
gets a personalized, per-user result. This is the whole point: the MCP server
hosted as a Databricks App preserves per-user identity through the app-to-app
hop, gated by CAN_USE on this app.
"""
from server import utils


def load_tools(mcp_server):
    @mcp_server.tool
    def whoami() -> dict:
        """Return the identity this MCP server is acting as for the current call.

        Proves the server runs as the calling *user* (on-behalf-of), not as its
        own service principal.
        """
        try:
            w = utils.get_user_authenticated_workspace_client()
            me = w.current_user.me()
            return {"acting_as": me.user_name, "display_name": me.display_name}
        except Exception as e:
            return {"error": str(e)}

    @mcp_server.tool
    def my_briefing() -> dict:
        """Return a short personalized briefing for the CURRENT user.

        Per-user by construction: the greeting and the (demo) task list are keyed
        to the caller's own identity from the forwarded token — a different user
        gets a different result, with no shared/leaked data. Use when the user
        asks for "my briefing", "my tasks", or "what's on my plate".
        """
        try:
            w = utils.get_user_authenticated_workspace_client()
            me = w.current_user.me()
            username = me.user_name or "unknown"
            # Deterministic per-user demo content derived from the user's identity.
            local = username.split("@")[0]
            tasks = [
                f"Review the Q3 plan owned by {local}",
                f"Approve pending access requests assigned to {local}",
                f"Reply to threads that mention {local}",
            ]
            return {
                "user": username,
                "greeting": f"Good day, {me.display_name or local}.",
                "your_tasks": tasks,
                "note": "This briefing is scoped to you via on-behalf-of auth.",
            }
        except Exception as e:
            return {"error": str(e), "message": "Failed to build briefing"}
