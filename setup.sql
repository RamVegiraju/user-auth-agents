-- Setup for the REAL-workspace path (USE_MOCK_BACKEND=false).
-- The two-identity boundary is enforced by UC grants + Lakebase grants,
-- NOT by application code.
--
--   USER auth: users get EXECUTE on the MCP service(s) they may use.
--   APP  auth: only the app's service principal can reach Lakebase memory.
--
-- Replace <APP_SP> with the app's service principal (client id / SP name),
-- and the HTTP MCP endpoints with the servers you chose from mcpservers.org.

------------------------------------------------------------------------------
-- 1. Register external MCP servers as UC connections + governed MCP services
------------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS main.mcp_demo;

-- DeepWiki (Devin) — remote, no-auth code/docs Q&A
CREATE CONNECTION IF NOT EXISTS deepwiki_conn
  TYPE HTTP
  OPTIONS (host 'https://mcp.deepwiki.com', port '443', base_path '/mcp');

-- Alpha Vantage — finance market data
CREATE CONNECTION IF NOT EXISTS alphavantage_conn
  TYPE HTTP
  OPTIONS (host 'https://mcp.alphavantage.co', port '443', base_path '/mcp');

-- NOTE: register each connection as an MCP *service* (main.mcp_demo.deepwiki,
-- main.mcp_demo.alphavantage) via the Databricks CLI / MCP setup, optionally
-- filtering exposed tools with include_tool_selectors. Grant EXECUTE on the
-- SERVICE (never USE CONNECTION) so users can't reach the raw backend.

------------------------------------------------------------------------------
-- 2. Per-user MCP grants (USER authorization)
------------------------------------------------------------------------------
--   alice -> dev docs only    bob -> finance only    carol -> both
GRANT EXECUTE ON `main`.`mcp_demo`.`deepwiki`     TO `alice@example.com`;
GRANT EXECUTE ON `main`.`mcp_demo`.`alphavantage` TO `bob@example.com`;
GRANT EXECUTE ON `main`.`mcp_demo`.`deepwiki`     TO `carol@example.com`;
GRANT EXECUTE ON `main`.`mcp_demo`.`alphavantage` TO `carol@example.com`;

-- The APP service principal does NOT need EXECUTE on the MCP services — those
-- calls run as the USER. It only needs Lakebase (below).

------------------------------------------------------------------------------
-- 3. Lakebase memory table (APP authorization / service principal only)
------------------------------------------------------------------------------
-- Run this part against the Lakebase PostgreSQL instance (psql), not UC SQL.
--
--   CREATE SCHEMA IF NOT EXISTS app_memory;
--   CREATE TABLE IF NOT EXISTS app_memory.interactions (
--     id          BIGSERIAL PRIMARY KEY,
--     thread_id   TEXT        NOT NULL,
--     actor       TEXT        NOT NULL,   -- which end user drove the turn
--     written_by  TEXT        NOT NULL DEFAULT 'app',
--     server      TEXT        NOT NULL,
--     query       TEXT        NOT NULL,
--     response    TEXT,
--     created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
--   );
--   CREATE INDEX ON app_memory.interactions (thread_id, created_at DESC);
--
-- Grant ONLY the app's service principal on this schema; do NOT grant end
-- users. That is what makes memory service-principal-only:
--   GRANT USAGE ON SCHEMA app_memory              TO "<APP_SP>";
--   GRANT SELECT, INSERT ON app_memory.interactions TO "<APP_SP>";
