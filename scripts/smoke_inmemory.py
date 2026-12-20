"""Talk to the server object directly, with no transport at all.

SDK v2's ``Client`` also accepts the server object itself and connects
in-process. The calls still go through the real protocol layer
(server/discover, tools/list, tools/call), just without bytes on a wire.
Useful as a first check that the server works before trying a transport.

    python scripts/smoke_inmemory.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import anyio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp import Client  # noqa: E402

from workbench.server import build_server  # noqa: E402


async def main() -> None:
    async with Client(build_server()) as client:
        print("protocol version:", client.protocol_version)
        tools = await client.list_tools()
        print("tools:", [tool.name for tool in tools.tools])
        good = await client.call_tool("define_mcp_term", {"term": "stdio"})
        print("stdio ->", good.structured_content["category"] if good.structured_content else None)
        bad = await client.call_tool("define_mcp_term", {"term": "tool/cal"})
        print("tool/cal -> isError:", bad.is_error)


if __name__ == "__main__":
    anyio.run(main)
