# User-Auth Agent — Databricks Apps Two-Identity Demo

Two Databricks Apps that make the [Databricks Apps **authorization**](https://docs.databricks.com/aws/en/dev-tools/databricks-apps/auth)
model concrete: one app, **two identities**, used side by side.

- **👤 User authorization (on-behalf-of):** the agent answers **as the logged-in
  user**. Its tools live in a **custom MCP server hosted as its own Databricks
  App**; the agent forwards the user's OBO token to that server, which enables
  **user authorization** and acts *as the user*. Per-user identity is preserved
  end to end across the app-to-app hop.
- **🤖 App authorization (service principal):** every turn is persisted to
  **Lakebase** memory using the agent app's **service principal**. End users have
  **no Lakebase grant**, so they cannot read the conversation store. The app acts
  *as itself*.

> Per the Databricks docs, *"end users cannot directly access resources granted
> only to the app's service principal"* — that's the boundary this demo makes
> concrete. Every app end user is a Databricks account user (SSO); user auth
> forwards their token, the SP handles shared/background state.

## Two apps

| App | Directory | Role |
|-----|-----------|------|
| `agent-user-auth` | `.` (repo root) | Streamlit chat + LangGraph agent + Lakebase memory |
| `agent-user-auth-mcp` | `mcp-server/` | Custom MCP server whose tools act on-behalf-of the caller |

## Architecture

```
   you (SSO) ──► agent-user-auth  (Streamlit chat App)
                 │
                 │  LangGraph ReAct agent (Claude Opus 5 via FM API)
                 │
                 ├─ 👤 tool call: HTTP Bearer = your forwarded OBO token
                 │        └─► agent-user-auth-mcp  (custom MCP server App, /mcp)
                 │                └─ user authorization ON → acts AS YOU
                 │                     tools: whoami, my_briefing
                 │
                 └─ 🤖 memory: CheckpointSaver(service principal)
                          └─► Lakebase (user-auth-agents-db)  ← users have no grant
```

The agent reaches the MCP server at that app's **`/mcp`** endpoint (FastMCP's
streamable-HTTP mount). Access is gated by **`CAN_USE`** on the MCP app; because
the MCP app has **user authorization** enabled, the forwarded token flows through
and its tools run as the caller.

## Components (verified live)

| Piece | Detail |
|-------|--------|
| Agent | `langgraph` `create_react_agent`, MCP tools, prompt-grounded |
| Model | `databricks-claude-opus-5` via `ChatDatabricks` (Foundation Model API) |
| MCP tools | `whoami`, `my_briefing` — served by `agent-user-auth-mcp`, act **as the user** (OBO) |
| Memory | `databricks-langchain` `CheckpointSaver` → Lakebase `user-auth-agents-db`, schema `app_memory` |

## Run locally (mock, no workspace)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py            # USE_MOCK_BACKEND defaults to true
```

Mock mode shows the UX and the two-identity narrative without calling Databricks.

## Run against the real workspace

```bash
export DATABRICKS_CONFIG_PROFILE=<profile>
USE_MOCK_BACKEND=false \
MCP_APP_URL=https://agent-user-auth-mcp-984752964297111.11.azure.databricksapps.com/mcp \
LLM_ENDPOINT=databricks-claude-opus-5 \
LAKEBASE_INSTANCE_NAME=user-auth-agents-db \
ALLOW_LOCAL_IDENTITY_FALLBACK=true \
.venv/bin/streamlit run app.py
```

`ALLOW_LOCAL_IDENTITY_FALLBACK=true` lets local runs present *your own* OAuth token
to the MCP server (there's no forwarded token outside the deployed app). Never set
it when deployed — it would let the SP stand in for the user and defeat the demo.

## Deploy to Databricks Apps

Deploy the **MCP server first** (the agent depends on its URL), then the agent.

```bash
# 1. MCP server app
cd mcp-server
databricks sync . /Workspace/Users/<you>/databricks_apps/agent-user-auth-mcp
databricks apps deploy agent-user-auth-mcp \
  --source-code-path /Workspace/Users/<you>/databricks_apps/agent-user-auth-mcp
#    Enable user authorization on this app (scope: sql) and grant CAN_USE to the
#    end users AND to the agent app's service principal.

# 2. Agent app
cd ..
databricks sync . /Workspace/Users/<you>/databricks_apps/agent-user-auth
databricks apps deploy agent-user-auth \
  --source-code-path /Workspace/Users/<you>/databricks_apps/agent-user-auth
#    Bind the Lakebase instance as a `database` resource named `database`
#    (auto-grants the agent SP CAN_CONNECT_AND_CREATE).
#    Enable user authorization on this app so the OBO token is forwarded.
```

Users must re-login after any user-auth scope change to get a freshly-scoped token.

## Files

| File | Purpose |
|------|---------|
| `app.py` | Streamlit chat UI; mock vs real turn dispatch; SP-boundary proof |
| `agent.py` | LangGraph agent; MCP tools called with the **user's** forwarded token; Claude model |
| `memory.py` | Lakebase `CheckpointSaver` built from the **service principal** |
| `app.yaml` | `agent-user-auth` config (command, env, `MCP_APP_URL`, Lakebase) |
| `mcp-server/` | The custom MCP server app (`agent-user-auth-mcp`) |
| `requirements.txt` | Verified working dependency set |
