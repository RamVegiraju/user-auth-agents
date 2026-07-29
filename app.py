"""MCP governance + Lakebase memory — the Databricks Apps two-identity model.

  👤 USER auth (OBO): each user can only chat with the MCP server(s) they hold a
     UC EXECUTE grant on. Ungranted servers are denied by Unity Catalog.
  🤖 APP auth (service principal): every interaction is written to Lakebase
     memory as the app. End users have NO Lakebase grant and cannot read memory.

Runs locally on the mock backend (default) and deploys unchanged to a real
workspace (USE_MOCK_BACKEND=false).
"""
from __future__ import annotations

import os
import uuid

import streamlit as st

from backend import get_backend
from models import MemoryRecord

st.set_page_config(page_title="MCP Governance + Memory", page_icon="🔐", layout="wide")

USE_MOCK = os.getenv("USE_MOCK_BACKEND", "true").lower() == "true"
KNOWN_USERS = ["alice", "bob", "carol"]


@st.cache_resource
def backend():
    return get_backend()


def current_user() -> str:
    if USE_MOCK:
        return st.session_state.get("mock_user", KNOWN_USERS[0])
    email = st.context.headers.get("x-forwarded-email") or "unknown@user"
    return email.split("@")[0]


def user_token() -> str | None:
    if USE_MOCK:
        return f"mock-token-for-{current_user()}"
    return st.context.headers.get("x-forwarded-access-token")


be = backend()

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("🔐 Identity")
    st.caption(f"Backend: **{'Mock (local)' if USE_MOCK else 'Real workspace'}**")
    if USE_MOCK:
        prev = st.session_state.get("mock_user")
        st.selectbox("Logged in as", KNOWN_USERS, key="mock_user")
        if prev != st.session_state.get("mock_user"):
            st.session_state.pop("thread_id", None)  # new user => new thread
        st.info("Switch users to watch MCP access change. In prod this identity "
                "comes from the forwarded user token, not a picker.")
    else:
        st.caption(f"User: **{current_user()}**")
        if not user_token():
            st.warning("No forwarded user token — enable user auth on the app.")

    st.divider()
    st.subheader("🤖 Service principal")
    st.caption("Writes all chat to Lakebase memory. Users cannot read it.")
    if st.button("Prove: can *I* (the user) read memory?"):
        try:
            be.user_cannot_read_memory(user_token(), current_user())
        except PermissionError as e:
            st.error(f"Denied ✅ — {e}")

user = current_user()
if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"{user}-{uuid.uuid4().hex[:8]}"
if "chat" not in st.session_state:
    st.session_state.chat = []

st.title("MCP governance + Lakebase memory")
st.markdown(
    "Two identities, one app. **You** call only the MCP servers you're granted; "
    "the **service principal** records every turn to Lakebase memory that you "
    "can't see."
)

# ---------------------------------------------------- which servers can THIS user reach
allowed = be.list_allowed_servers(user_token(), user)
allowed_keys = [s.key for s in allowed]

left, right = st.columns([3, 2])

with left:
    st.subheader("👤 Chat (runs as you)")
    if allowed:
        st.caption("Your granted MCP servers: " + ", ".join(f"`{s.display_name}`" for s in allowed))
    else:
        st.warning(f"`{user}` has no MCP grants.")

    # Let the user aim at any known server, incl. ones they lack — to show denial.
    from servers import SERVERS
    target = st.selectbox(
        "MCP server",
        list(SERVERS.keys()),
        format_func=lambda k: SERVERS[k].display_name
        + ("" if k in allowed_keys else "  🔒 (not granted)"),
    )
    prompt = st.chat_input("Ask something…")

    for turn in st.session_state.chat:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])

    if prompt:
        st.session_state.chat.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        # USER-auth MCP call — UC gates it.
        result = be.call_mcp(user_token(), user, target, prompt)
        response = result.output if result.allowed else f"🔒 {result.error}"

        with st.chat_message("assistant"):
            st.markdown(response)
        st.session_state.chat.append({"role": "assistant", "content": response})

        # SP-auth memory write — happens for EVERY turn, allowed or denied.
        be.remember(MemoryRecord(
            id="", thread_id=st.session_state.thread_id, actor=user,
            server=target, query=prompt, response=response,
        ))

with right:
    st.subheader("🤖 Lakebase memory (service-principal view)")
    st.caption("What the SP persists across all users. Not visible to end users.")
    mem = be.recent_memory(limit=20)
    if mem:
        st.dataframe(
            [{"actor": m.actor, "server": m.server, "query": m.query,
              "written_by": m.written_by.value} for m in mem],
            use_container_width=True, hide_index=True,
        )
        st.caption(f"{len(mem)} recent interaction(s). `written_by` is always `app`; "
                   f"`actor` records which user drove the turn.")
    else:
        st.caption("No interactions captured yet — send a chat message.")

st.divider()
with st.expander("How this maps to Databricks app authorization"):
    st.markdown(
        "- **User auth** → the forwarded `x-forwarded-access-token` is passed to "
        "`DatabricksMCPClient(access_token=...)`. Unity Catalog checks each user's "
        "`EXECUTE` grant on the MCP service, so a user only ever reaches their "
        "granted servers — enforcement is in UC, not app code.\n"
        "- **App auth** → memory is written with `psycopg` using an OAuth token "
        "minted for the app's **service principal** (`WorkspaceClient().database."
        "generate_database_credential`). End users hold no Lakebase grant, so "
        "there's no route for them to read memory — proven by the sidebar button.\n"
        "- Result: users reach a resource the app governs per-identity, and the SP "
        "captures a complete cross-user audit/memory trail users can't touch."
    )
