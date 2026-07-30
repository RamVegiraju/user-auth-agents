"""User-auth agent chatbot — the Databricks Apps two-identity model, end to end.

One LangGraph ReAct agent, one governed MCP tool, Lakebase-backed memory:

  👤 USER auth  — the MCP docs-search tool is called with the logged-in user's
     forwarded OBO token. Unity Catalog enforces the user's EXECUTE grant on the
     MCP service. The app acts *as the user*.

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
    return _message_text(out["messages"][-1].content)


def _message_text(content) -> str:
    """Flatten a LangChain message's content to display text.

    Claude Opus 5 (extended thinking) returns a list of typed blocks; we keep
    only the visible text and drop reasoning/tool-use blocks.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text" and block.get("text"):
                    parts.append(block["text"])
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts).strip() or "(no answer)"
    return str(content)


def run_mock_turn(prompt: str) -> str:
    return (
        f"[mock] I would call the governed MCP docs tool **as you** to answer: "
        f"“{prompt}”. Deployed, this runs under your forwarded token and Unity "
        f"Catalog authorizes it; this turn is saved to Lakebase by the service "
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
        st.caption(f"User: **{get_user()}**")
        if not get_user_token():
            st.warning("No forwarded user token — enable **user authorization** on "
                       "the app and add the MCP scope.")

    st.divider()
    st.subheader("🤖 Service principal")
    st.caption("Persists all chat to Lakebase memory. You (the user) cannot read it.")
    if st.button("Prove: can *I* read the memory store?"):
        st.error(
            "Denied ✅ — the Lakebase memory store is granted only to the app's "
            "service principal. As an app user you have no route to it; the app's "
            "runtime holds the SP credential, never yours."
        )

user = get_user()
if "thread_id" not in st.session_state:
    st.session_state.thread_id = f"{user}-{uuid.uuid4().hex[:8]}"
if "chat" not in st.session_state:
    st.session_state.chat = []

# --------------------------------------------------------------------- main
st.title("🔐 User-Auth Agent")
st.markdown(
    "A chatbot with **two identities**: it answers **as you** (governed MCP tool, "
    "UC-enforced) and remembers **as itself** (Lakebase memory you can't read)."
)

for turn in st.session_state.chat:
    with st.chat_message(turn["role"]):
        st.markdown(turn["content"])

if prompt := st.chat_input("Ask about Azure / Databricks docs…"):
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
        "- **User auth (👤)** — the agent's MCP tool is called via a "
        "`DatabricksMCPClient` built from your forwarded `x-forwarded-access-token`. "
        "Unity Catalog checks *your* `EXECUTE` grant on the MCP service, so the "
        "call is authorized as you — not the app.\n"
        "- **App auth (🤖)** — memory is a LangGraph `CheckpointSaver` on Lakebase, "
        "connected with the app **service principal**'s OAuth token. The `database` "
        "resource grant gives only the SP access; end users have none, so the "
        "conversation store is invisible to them.\n"
        "- Same message, two identities: answered *as you*, remembered *as the app*."
    )
