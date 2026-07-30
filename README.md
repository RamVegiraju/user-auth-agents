# User-Auth Agent — Databricks Apps Two-Identity Demo

A minimal chatbot that showcases the [Databricks Apps **authorization**](https://docs.databricks.com/aws/en/dev-tools/databricks-apps/auth)
model: one app, **two identities**, used side by side.

- **👤 User authorization (on-behalf-of):** the agent answers **as the logged-in
  user**. Its documentation-search tool is a **governed MCP service** called with
  the user's forwarded OBO token, so **Unity Catalog enforces the user's own
  `EXECUTE` grant**. The app acts *as the user*.
- **🤖 App authorization (service principal):** every turn is persisted to
  **Lakebase** memory using the app's **service principal**. End users have **no
  Lakebase grant**, so they cannot read the conversation store. The app acts
  *as itself*.

> Per the Databricks docs, *"end users cannot directly access resources granted
> only to the app's service principal"* — that's the boundary this demo makes
> concrete. Every app end user is a Databricks account user (SSO); user auth
> forwards their token, the SP handles shared/background state.

## Architecture

```
   you (SSO) ──► Databricks App (Streamlit chat)
                 │
                 │  LangGraph ReAct agent (Claude Opus 5 via FM API)
                 │
                 ├─ 👤 tool call: DatabricksMCPClient(user OBO token)
                 │        └─► AI Gateway MCP service (UC EXECUTE checked)  ─► Microsoft Learn Docs
                 │
                 └─ 🤖 memory: CheckpointSaver(service principal)
                          └─► Lakebase (app_memory)   ← users have no grant
```

## Components (all verified live)

| Piece | Detail |
|-------|--------|
| Agent | `langgraph` `create_react_agent`, one tool, prompt-grounded |
| Model | `databricks-claude-opus-5` via `ChatDatabricks` (Foundation Model API) |
| MCP tool | `ram_artifacts.mcp_demo.mslearn` (Microsoft Learn Docs) — governed via UC connection + MCP service |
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
MCP_SERVICE=ram_artifacts.mcp_demo.mslearn \
LLM_ENDPOINT=databricks-claude-opus-5 \
LAKEBASE_INSTANCE_NAME=user-auth-agents-db \
.venv/bin/streamlit run app.py
```

## Deploy to Databricks Apps

See [`setup.sql`](setup.sql) for the one-time UC setup (MCP connection + service +
per-user `EXECUTE` grants). Then:

1. Create the app; bind the Lakebase instance as a **`database`** resource named
   `database` (auto-grants the app SP `CAN_CONNECT_AND_CREATE`).
2. **Enable user authorization** on the app and add the MCP OAuth scope
   (workspace admin; Public Preview).
3. Deploy — `app.yaml` sets `USE_MOCK_BACKEND=false`:
   ```bash
   databricks apps deploy user-auth-agents --source-code-path .
   ```

## Files

| File | Purpose |
|------|---------|
| `app.py` | Streamlit chat UI; mock vs real turn dispatch; SP-boundary proof |
| `agent.py` | LangGraph agent, MCP tool built from the **user** identity, Claude model |
| `memory.py` | Lakebase `CheckpointSaver` built from the **service principal** |
| `app.yaml` | Databricks Apps config (command, env, `valueFrom` Lakebase) |
| `setup.sql` | UC connection + MCP service registration + per-user EXECUTE grants |
| `requirements.txt` | Verified working dependency set |
