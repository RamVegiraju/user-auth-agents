-- One-time setup for the User-Auth Agent two-app demo.
-- These are Databricks CLI / REST calls (not SQL DDL), kept here as the canonical
-- record of what to create. Run them as shell commands with the Databricks CLI.
--
-- Boundary this demo enforces:
--   👤 The MCP tools run AS THE USER — the agent app forwards the user's OBO token
--      to the custom MCP server app (agent-user-auth-mcp), which has user
--      authorization enabled. Access to that app is gated by CAN_USE.
--   🤖 Lakebase memory is granted to the agent app's SERVICE PRINCIPAL only (via
--      the `database` app resource). End users have no Lakebase grant, so they
--      cannot read the conversation store.

/*
PROFILE=<your-profile>
YOU=<you>@<domain>

# ── 1. Custom MCP server app (agent-user-auth-mcp) ────────────────────────────
databricks apps create agent-user-auth-mcp -p "$PROFILE"
databricks sync ./mcp-server \
  /Workspace/Users/${YOU}/databricks_apps/agent-user-auth-mcp -p "$PROFILE"
databricks apps deploy agent-user-auth-mcp \
  --source-code-path /Workspace/Users/${YOU}/databricks_apps/agent-user-auth-mcp -p "$PROFILE"

# Enable USER AUTHORIZATION on the MCP app (scope: sql) so the caller's token is
# forwarded and its tools act as the user.
databricks apps update agent-user-auth-mcp -p "$PROFILE" \
  --json '{"user_api_scopes":["sql"]}'

# Grant CAN_USE on the MCP app to each end user AND to the agent app's SP so the
# agent (acting as the user) may invoke it. (Grant to a group in real deployments.)
#   Set via the app Permissions UI, or the permissions API for the app resource.

# ── 2. Lakebase memory instance (app SP only) ─────────────────────────────────
databricks database create-database-instance -p "$PROFILE" --json '{
  "name": "user-auth-agents-db", "capacity": "CU_1"
}'
# Bind it to the agent app as a `database` resource named `database` (permission
# CAN_CONNECT_AND_CREATE). That auto-grants ONLY the agent SP access — do NOT grant
# end users. databricks-langchain's CheckpointSaver creates the checkpoint tables
# in the app_memory schema on first run.

# ── 3. Agent app (agent-user-auth) ────────────────────────────────────────────
databricks apps create agent-user-auth -p "$PROFILE"
databricks sync . /Workspace/Users/${YOU}/databricks_apps/agent-user-auth -p "$PROFILE"
databricks apps deploy agent-user-auth \
  --source-code-path /Workspace/Users/${YOU}/databricks_apps/agent-user-auth -p "$PROFILE"
# Enable user authorization on the agent app so the OBO token is forwarded to the
# MCP app. app.yaml sets MCP_APP_URL to the MCP app's /mcp endpoint.
*/
