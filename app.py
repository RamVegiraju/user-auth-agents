"""User-auth agent chatbot — the Databricks Apps two-identity model, end to end.

One LangGraph ReAct agent, custom MCP tools, Lakebase-backed memory:

  👤 USER auth  — the MCP tools are served by our custom MCP server App and
     called with the logged-in user's forwarded OBO token, so they run as the
     user (OBO). The app acts *as the user*.

  🤖 APP auth   — every turn is persisted to Lakebase via the app's service
     principal. Users have no Lakebase grant, so they cannot read memory. The
     app acts *as itself*.

Runs locally in mock mode (USE_MOCK_BACKEND=true, no workspace) and deploys
unchanged to Databricks Apps (USE_MOCK_BACKEND=false).
"""
from __future__ import annotations

import os
import uuid

import streamlit as st

st.set_page_config(page_title="User-Auth Agent", page_icon="🔐", layout="wide")

USE_MOCK = os.getenv("USE_MOCK_BACKEND", "true").lower() == "true"


def get_user() -> str:
    """Logged-in user. Deployed: from forwarded headers. Local: your identity."""
    if USE_MOCK:
        return st.session_state.get("mock_user", "local-user")
    email = st.context.headers.get("x-forwarded-email")
    if email:
        return email
    # Deployed but header missing (e.g. user auth not enabled yet).
    return "unknown-user"


def get_user_token() -> str | None:
    """The user's forwarded OBO token — only present when deployed w/ user auth."""
    if USE_MOCK:
        return None
    return st.context.headers.get("x-forwarded-access-token")


def whoami_user_and_app(user_token: str | None) -> tuple[str, str]:
    """Return (identity the MCP tool runs as, identity memory runs as).

    Deployed, these differ: the user (from the forwarded token) vs the app's
    service principal. This *is* the user-auth-vs-app-auth difference, shown by
    two real API calls. To actually attempt (and be refused) the SP-only access,
    see probe_user_lakebase_access.
    """
    import os as _os

    from databricks.sdk import WorkspaceClient

    # 👤 user identity — from the forwarded OBO token
    if user_token:
        host = _os.getenv("DATABRICKS_HOST") or WorkspaceClient().config.host
        uw = WorkspaceClient(host=host, token=user_token, auth_type="pat")
        user_ident = uw.current_user.me().user_name
    else:
        user_ident = "(no forwarded token)"

    # 🤖 app identity — the service principal the app runs as
    app_ident = WorkspaceClient().current_user.me().user_name
    return user_ident, app_ident


def probe_user_lakebase_access(user_token: str | None) -> dict:
    """Try to reach the Lakebase memory instance AS THE USER, and report reality.

    Acting on your behalf (OBO) must clear TWO independent gates before it can
    touch Lakebase — and this probe reports exactly which one stops it:

      GATE 1 — SCOPE: the agent app requests only `mcp.external`, so the forwarded
        token has NO `postgres` scope. The database API is simply not on this
        app's keycard, for ANY user (admins included). This is the least-privilege
        wall the demo actually hits → status "scope_blocked".
      GATE 2 — GRANT: even *with* a postgres scope, a normal user holds no
        CAN_CONNECT on the instance (only the app SP does) → status "denied". A
        workspace admin / Postgres superuser would bypass this grant → "bypassed".

    Returns {status, gate, detail}. status ∈
      {"scope_blocked","denied","bypassed","no_token"}.
    """
    import os as _os

    from databricks.sdk import WorkspaceClient

    if not user_token:
        return {"status": "no_token", "gate": None,
                "detail": "No forwarded user token — enable user authorization on the app."}

    instance = _os.getenv("LAKEBASE_INSTANCE_NAME", "user-auth-agents-db")
    host = _os.getenv("DATABRICKS_HOST") or WorkspaceClient().config.host
    uw = WorkspaceClient(host=host, token=user_token, auth_type="pat")

    # Attempt the privileged action end users shouldn't have: mint a Lakebase
    # credential for the instance.
    try:
        uw.database.generate_database_credential(
            instance_names=[instance], request_id="boundary-probe"
        )
    except Exception as e:
        msg = str(e)
        # GATE 1: token was never granted the postgres scope → API-level refusal,
        # before any per-object grant is even consulted.
        if "required scopes" in msg or "postgres" in msg.lower():
            return {"status": "scope_blocked", "gate": "scope", "detail": f"{type(e).__name__}: {e}"}
        # GATE 2: token had the scope, but this user has no grant on the instance.
        return {"status": "denied", "gate": "grant", "detail": f"{type(e).__name__}: {e}"}

    # Got a credential: passed both gates. Only happens for an admin/superuser
    # whose token carries the scope AND who bypasses the instance grant.
    return {"status": "bypassed", "gate": None,
            "detail": "Credential issued — this identity cleared the scope gate and "
                      "bypasses the instance grant (workspace admin / Postgres "
                      "superuser). A non-admin end user does not get here."}


# ---- Real agent + memory (only imported/opened when not mocking) ------------
@st.cache_resource
def get_checkpointer():
    from memory import open_checkpointer

    cp = open_checkpointer()
    cp.setup()  # create checkpoint tables if needed (idempotent)
    return cp


def run_agent_turn(user_token: str | None, thread_id: str, prompt: str) -> str:
    """Run one agent turn: MCP tool as the user, memory as the SP."""
    from langchain_core.messages import HumanMessage

    from agent import build_agent

    checkpointer = get_checkpointer()
    agent, _ = build_agent(user_token=user_token, checkpointer=checkpointer)
    cfg = {"configurable": {"thread_id": thread_id}}
    out = agent.invoke({"messages": [HumanMessage(prompt)]}, cfg)
    return _message_text(out["messages"][-1])


def _blocks_to_text(blocks: list) -> str:
    """Keep only visible text blocks; drop reasoning/tool-use blocks."""
    parts = []
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
            parts.append(block["text"])
        elif isinstance(block, str):
            parts.append(block)
    return "\n".join(parts).strip()


def _message_text(message) -> str:
    """Extract display text from the final agent message.

    Claude Opus 5 (extended thinking) returns content as a list of typed blocks
    (reasoning + text). Depending on the path, `.text`/`.content` may even be a
    *JSON-serialized string* of that block list (seen on the tool-error path),
    so we parse that case too rather than printing raw JSON.
    """
    import json

    candidates = []
    text = getattr(message, "text", None)
    if callable(text):
        try:
            text = text()
        except Exception:
            text = None
    candidates.append(text)
    candidates.append(getattr(message, "content", None))
    if not hasattr(message, "content"):
        candidates.append(message)

    for cand in candidates:
        if isinstance(cand, list):
            flattened = _blocks_to_text(cand)
            if flattened:
                return flattened
        elif isinstance(cand, str):
            s = cand.strip()
            # If the string is actually a serialized block list, parse it.
            if s.startswith("[") and '"type"' in s:
                try:
                    flattened = _blocks_to_text(json.loads(s))
                    if flattened:
                        return flattened
                except Exception:
                    pass
            elif s:
                return s
    return "(no answer)"


def run_mock_turn(prompt: str) -> str:
    return (
        f"[mock] I would call the custom MCP tools **as you** to answer: "
        f"“{prompt}”. Deployed, this runs on the MCP server app under your "
        f"forwarded token (OBO); this turn is saved to Lakebase by the service "
        f"principal."
    )


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.header("🔐 Identity")
    st.caption(f"Backend: **{'Mock (local)' if USE_MOCK else 'Databricks workspace'}**")
    if USE_MOCK:
        st.text_input("Logged in as (mock)", value="local-user", key="mock_user")
        st.info("Locally there's no forwarded token. Deployed, the identity comes "
                "from your Databricks SSO login (x-forwarded-access-token).")
    else:
        st.caption(f"User (from `x-forwarded-email`): **{get_user()}**")
        if not get_user_token():
            st.warning("No forwarded user token — enable **user authorization** on "
                       "the app and add the MCP scope.")

    st.divider()
    st.subheader("🤖 Two identities, one app")
    st.caption("The MCP tools run as *you*; memory runs as the *app*. Verify live:")
    if st.button("Who runs each action?"):
        try:
            user_ident, app_ident = whoami_user_and_app(get_user_token())
            st.markdown(
                f"- 👤 **MCP tools** run as: `{user_ident}`\n"
                f"- 🤖 **Lakebase memory** runs as: `{app_ident}`"
            )
            if user_ident != app_ident and not user_ident.startswith("("):
                st.success("Two distinct identities ✅ — user authorization for the "
                           "tool, app (service principal) authorization for memory.")
            else:
                st.info("Deployed with user auth, these differ: your SSO identity "
                        "vs the app service principal.")
        except Exception as e:
            st.warning(f"Could not resolve identities: {e}")
    st.caption(
        "Memory is written **only** as the service principal — the app never "
        "connects to Lakebase with your token (see `memory.py`). End users hold "
        "no `CAN_CONNECT` grant on the instance, so they have no route to it."
    )

    st.divider()
    st.subheader("🚫 Prove the boundary")
    st.caption("Try to reach the Lakebase memory store **as you** (your forwarded "
               "token). The agent app requests only the `mcp.external` scope, so "
               "your token has no `postgres` scope — the database API isn't on this "
               "app's keycard at all.")
    if st.button("Try to read memory as me"):
        if USE_MOCK:
            st.info("Mock mode has no real Lakebase. Deployed, your token lacks the "
                    "`postgres` scope, so the attempt is refused at the scope gate.")
        else:
            with st.spinner("Attempting Lakebase access with your token…"):
                res = probe_user_lakebase_access(get_user_token())
            if res["status"] == "scope_blocked":
                st.success("Refused at the **scope gate** ✅ — the agent app requests "
                           "only `mcp.external`, so your token was never issued a "
                           "`postgres` scope. Least privilege: this app *cannot* reach "
                           "Lakebase as you, admin or not. Memory stays SP-only.")
                st.code(res["detail"], language="text")
            elif res["status"] == "denied":
                st.success("Refused at the **grant gate** ✅ — your token had the scope, "
                           "but you hold no `CAN_CONNECT` on the instance. Only the app "
                           "service principal is granted.")
                st.code(res["detail"], language="text")
            elif res["status"] == "bypassed":
                st.warning("Connection succeeded — **only because you're a workspace "
                           "admin / Postgres superuser** (scope present *and* grant "
                           "bypassed). Not the end-user experience: a non-admin is "
                           "refused. The SP-only boundary still holds.")
                st.code(res["detail"], language="text")
            else:  # no_token
                st.info(res["detail"])

user = get_user()
if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"{user}-{uuid.uuid4().hex[:8]}"
if "chat" not in st.session_state:
    st.session_state.chat = []

# --------------------------------------------------------------------- main
st.title("🔐 User-Auth Agent")
st.markdown(
    "A chatbot with **two identities**: it answers **as you** (custom MCP tools, "
    "OBO) and remembers **as itself** (Lakebase memory you can't read)."
)

for turn in st.session_state.chat:
    with st.chat_message(turn["role"]):
        st.markdown(turn["content"])

if prompt := st.chat_input("Ask for your briefing, or who you're acting as…"):
    st.session_state.chat.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Thinking (calling MCP tool as you)…"):
            try:
                if USE_MOCK:
                    answer = run_mock_turn(prompt)
                else:
                    answer = run_agent_turn(get_user_token(), st.session_state.thread_id, prompt)
            except Exception as e:  # surface auth/permission errors honestly
                answer = f"⚠️ {type(e).__name__}: {e}"
        st.markdown(answer)
    st.session_state.chat.append({"role": "assistant", "content": answer})

st.divider()
with st.expander("How this maps to Databricks app authorization"):
    st.markdown(
        "- **User auth (👤)** — the agent's MCP tools live on our custom MCP server "
        "App and are called by forwarding your `x-forwarded-access-token` as a "
        "Bearer. That app has user authorization enabled, so its tools run as *you* "
        "— not the agent app.\n"
        "- **App auth (🤖)** — memory is a LangGraph `CheckpointSaver` on Lakebase, "
        "connected with the app **service principal**'s OAuth token. The `database` "
        "resource grant gives only the SP access; end users have none, so the "
        "conversation store is invisible to them.\n"
        "- Same message, two identities: answered *as you*, remembered *as the app*."
    )

with st.expander("📖 Terminology — the key distinctions"):
    st.markdown(
        "**App auth vs user auth — *which identity acts?***\n"
        "- **App authorization (SP):** the app acts as *itself*, a service "
        "principal. All users share the SP's permissions. Use for **shared / "
        "background** work (here: memory).\n"
        "- **User authorization (OBO):** the app acts as *you*, via your forwarded "
        "token. Unity Catalog enforces *your* permissions. Use for **per-user** "
        "work (here: the MCP tools).\n\n"
        "**Scope vs grant — *two independent gates on the OBO path***\n"
        "- **Scope** (set on the *app*, `user_api_scopes`): coarse, API-level — "
        "*can this app touch this API at all, for any user?* Least privilege: the "
        "app requests only what it needs.\n"
        "- **Grant** (Unity Catalog / resource, per *user*): fine, object-level — "
        "*does this user have permission on this specific object?*\n"
        "- Both must pass. Missing scope fails **before** any grant check — that's "
        "why *this* app can't reach Lakebase as you: it requests only `mcp.external`, "
        "so your token has no `postgres` scope. Admins bypass *grants*, not *scopes*.\n\n"
        "**Forwarded headers — *display vs credential***\n"
        "- `x-forwarded-email` → a plaintext label (the sidebar \"User:\" line).\n"
        "- `x-forwarded-access-token` → the OAuth **OBO token**, the real credential "
        "used to act as you."
    )
