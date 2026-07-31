# User-Auth MCP Server (Databricks App)

A custom MCP server hosted as its own Databricks App. It exposes tools that act
**on behalf of the calling user** (OBO), so Unity Catalog enforces each user's
own permissions.

## Why this is hosted as an App (not a UC HTTP connection)

- **App-hosted MCP** access is gated by the app's **`CAN_USE`** permission, and
  when **user authorization** is enabled on this app, the caller's token is
  forwarded so tools run **as the user**. This is the path that preserves
  per-user access end to end.
- An **external MCP** registered as a UC HTTP connection is proxied through the
  connection's own auth mode (shared bearer / per-user OAuth) — the caller's
  forwarded token is *not* passed through, so a shared-bearer connection can't
  do per-user OBO.

## Tools

| Tool | What it does |
|------|--------------|
| `whoami` | Returns the identity the server is acting as — proves it runs as the calling *user* (OBO), not its own SP. |
| `my_briefing` | Returns a short per-user briefing/task list keyed to the caller's own identity from the forwarded token. |

Both tools resolve the caller via `current_user.me()` using the forwarded token,
so a different user gets a different result with no shared/leaked data.

## Deploy

```bash
databricks apps create agent-user-auth-mcp
databricks sync . /Workspace/Users/<you>/databricks_apps/agent-user-auth-mcp
databricks apps deploy agent-user-auth-mcp --source-code-path <that path>
```

Then **enable user authorization** on this app (scope: `sql`) and grant
**`CAN_USE`** to the users — and to the calling agent app's service principal —
that may invoke it.

The agent calls this server at:
`https://<mcp-app-host>/mcp`  (FastMCP streamable-HTTP endpoint)
