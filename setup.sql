-- One-time Unity Catalog setup for the User-Auth Agent demo.
-- These use the AI Gateway MCP REST API (no SQL DDL for MCP services in Beta),
-- so run them as shell commands with the Databricks CLI, not in a SQL editor.
-- Kept in this file as the canonical, tested record of what to create.
--
-- Boundary: users get EXECUTE on the MCP SERVICE (never USE CONNECTION), so the
-- agent can call it *as the user*. Lakebase memory is granted to the app SP only
-- (via the `database` app resource), so end users can't read the store.

/*
CATALOG=ram_artifacts
SCHEMA=mcp_demo
PROFILE=<your-profile>

# 1. Schema
databricks schemas create "$SCHEMA" "$CATALOG" -p "$PROFILE" \
  --comment "User-auth MCP governance + Lakebase memory demo"

# 2. HTTP connection to the external MCP server (Microsoft Learn Docs, no-auth)
databricks api post "/api/2.1/unity-catalog/connections" -p "$PROFILE" --json '{
  "name": "mslearn_conn",
  "connection_type": "HTTP",
  "options": {
    "host": "https://learn.microsoft.com",
    "base_path": "/api/mcp",
    "is_mcp_connection": "true",
    "bearer_token": "unused-server-ignores-auth"
  },
  "comment": "External MCP - Microsoft Learn Docs"
}'

# 3. Register the governed MCP service
databricks api post \
  "/api/2.1/unity-catalog/mcp-services?parent=schemas/${CATALOG}.${SCHEMA}&mcp_service_id=mslearn" \
  -p "$PROFILE" --json '{
    "comment": "Microsoft Learn governed MCP service",
    "config": {
      "connection": { "name": "connections/mslearn_conn" },
      "include_tool_selectors": ["*"]
    }
  }'

# 4. Grant EXECUTE on the SERVICE to each user who may use the agent.
#    (Grant to a group in real deployments; here, individual users.)
databricks api patch \
  "/api/2.1/unity-catalog/permissions/mcp_service/${CATALOG}.${SCHEMA}.mslearn" \
  -p "$PROFILE" --json '{
    "changes": [ { "principal": "someone@example.com", "add": ["EXECUTE"] } ]
  }'

# 5. Client call URL used by the app (databricks-mcp DatabricksMCPClient):
#    https://<workspace-host>/ai-gateway/mcp-services/ram_artifacts.mcp_demo.mslearn

# 6. Lakebase memory: create a provisioned instance and bind it to the app as a
#    `database` resource (permission CAN_CONNECT_AND_CREATE). That auto-grants the
#    app service principal — and ONLY the SP — access. Do NOT grant end users.
#    databricks-langchain's CheckpointSaver creates the checkpoint tables in the
#    app_memory schema on first run.
databricks database create-database-instance -p "$PROFILE" --json '{
  "name": "user-auth-agents-db", "capacity": "CU_1"
}'
*/
