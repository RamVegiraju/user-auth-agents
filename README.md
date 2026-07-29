# MCP Governance + Lakebase Memory — Databricks Apps Two-Identity Demo

A prototype of the [Databricks Apps **app authorization**](https://docs.databricks.com/aws/en/dev-tools/databricks-apps/auth#app-authorization)
model, applied to a realistic architecture: **governed MCP servers per user** +
**shared agent memory in Lakebase** written by the service principal.

Inspired by [mcp-governance-ai-gateway](https://github.com/RamVegiraju/mcp-governance-ai-gateway)
(per-user MCP access via UC) and [langgraph-supervisor-dbx-apps](https://github.com/RamVegiraju/langgraph-supervisor-dbx-apps)
(Lakebase-backed memory).

## The two identities

| Concern | Identity | Enforcement (real path) |
|---------|----------|-------------------------|
| Call an MCP server (DeepWiki, Alpha Vantage) | 👤 **User** (OBO token) | UC `EXECUTE` grant on the MCP **service** |
| Write every chat interaction to memory | 🤖 **Service principal** | SP-only grant on Lakebase `app_memory` |
| Read memory / cross-user history | 🤖 **Service principal only** | End users have **no Lakebase grant → denied** |

The boundary is provable **both ways**:
- A user granted DeepWiki only is **denied by UC** when calling Alpha Vantage.
- Every turn is captured in Lakebase **as the SP**, but the user **cannot read it** (sidebar "Prove" button).

### Grant matrix (demo)

| User | DeepWiki (dev docs) | Alpha Vantage (finance) |
|------|:---:|:---:|
| alice | ✅ | 🔒 |
| bob | 🔒 | ✅ |
| carol | ✅ | ✅ |

## Run it now (mock, no workspace)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py          # USE_MOCK_BACKEND defaults to true
```

Then:
1. Pick a user in the sidebar. The granted-servers list changes per user.
2. Chat against a granted server → you get a response, and it appears in the
   right-hand **Lakebase memory** panel (written by the SP).
3. Aim at a 🔒 server you're *not* granted → **denied** (UC would block it in prod).
4. Click **"Prove: can I read memory?"** → denied; memory is SP-only.

## Deploy to a real workspace (stage 2)

1. Run [`setup.sql`](setup.sql): register the MCP connections + services, grant
   `EXECUTE` per user, create the Lakebase `app_memory.interactions` table, and
   grant it to the app SP only.
2. Create the app; bind a **Lakebase** instance as a `database` resource named
   `lakebase`; **enable user authorization** with the MCP/`sql` scopes.
3. Deploy — `app.yaml` already sets `USE_MOCK_BACKEND=false`:
   ```bash
   databricks apps deploy mcp-memory-demo --source-code-path .
   ```

## Where the boundary lives in code

- **User auth** → `backend_real.py::call_mcp`: `DatabricksMCPClient(access_token=<user OBO token>)`. UC checks EXECUTE; ungranted servers are rejected.
- **App auth** → `backend_real.py::_lakebase_conn` + `remember`: `psycopg` with an OAuth token minted for the SP via `WorkspaceClient().database.generate_database_credential`.

## Files

| File | Purpose |
|------|---------|
| `app.py` | Streamlit chat; per-user MCP calls + SP memory panel |
| `backend.py` | Interface split along the identity boundary + mock/real toggle |
| `backend_mock.py` | In-memory simulation of UC grants + Lakebase memory |
| `backend_real.py` | Real wiring: `databricks-mcp` (user) + `psycopg`/Lakebase (SP) |
| `servers.py` | MCP server catalog + per-user grant matrix (mock source of truth) |
| `models.py` | Pydantic models (`Identity`, `MCPServer`, `ToolResult`, `MemoryRecord`) |
| `setup.sql` | UC connections/services, per-user grants, Lakebase table + SP grant |
| `app.yaml` | Databricks Apps config (command, env, `valueFrom` Lakebase) |
