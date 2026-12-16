"""Run as `python -m mcp_server` with MEDIFLOW_URL and MEDIFLOW_AGENT_KEY set."""

import os
import sys

import anyio
import httpx
from mcp.server.stdio import stdio_server

from mcp_server.server import build_server


async def serve(url: str, key: str) -> None:
    with httpx.Client(base_url=url, headers={"Authorization": f"Bearer {key}"}, timeout=30) as http:
        server = build_server(http)
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())


def main() -> None:
    url, key = os.environ.get("MEDIFLOW_URL"), os.environ.get("MEDIFLOW_AGENT_KEY")
    if not url or not key:
        sys.exit("Set MEDIFLOW_URL and MEDIFLOW_AGENT_KEY.")
    local = url.startswith(("http://localhost", "http://127.0.0.1"))
    if not (url.startswith("https://") or local):
        sys.exit("MEDIFLOW_URL must use https (http is allowed only for localhost).")
    anyio.run(serve, url, key)


if __name__ == "__main__":
    main()
