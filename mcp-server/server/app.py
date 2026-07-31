"""FastMCP server exposing per-user document tools over HTTP.

Hosted as a Databricks App. Access to this app is gated by the app's CAN_USE
permission (who may call it); when USER authorization is enabled, the caller's
token is forwarded so tools can act as the user. See server/tools.py.
"""
from fastapi import FastAPI, Request
from fastmcp import FastMCP

from .tools import load_tools
from .utils import header_store

mcp_server = FastMCP(name="user-auth-mcp-server")
load_tools(mcp_server)

# stateless_http=True: each request self-contained (some MCP clients don't send
# mcp-session-id; also plays nicely with horizontally scaled Apps).
mcp_app = mcp_server.http_app(stateless_http=True)

app = FastAPI(
    title="User-Auth MCP Server",
    description="Custom MCP server that acts on behalf of the calling user.",
    version="0.1.0",
    lifespan=mcp_app.lifespan,
)


@app.get("/", include_in_schema=False)
async def serve_index():
    return {"message": "User-Auth MCP Server is running", "status": "healthy"}


combined_app = FastAPI(
    title="Combined MCP App",
    routes=[*mcp_app.routes, *app.routes],
    lifespan=mcp_app.lifespan,
)


@combined_app.middleware("http")
async def capture_headers(request: Request, call_next):
    """Capture request headers so tools can read the forwarded user token."""
    header_store.set(dict(request.headers))
    return await call_next(request)
