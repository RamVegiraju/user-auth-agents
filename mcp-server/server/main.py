"""Entry point: start the MCP server with uvicorn.

Databricks Apps injects DATABRICKS_APP_PORT; bind to it (default 8000).
"""
import argparse
import os

import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Start the MCP server")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("DATABRICKS_APP_PORT", "8000")),
        help="Port to run the server on",
    )
    args = parser.parse_args()
    uvicorn.run("server.app:combined_app", host="0.0.0.0", port=args.port)
