"""Command line entry point: ``python -m workbench.server``.

The same server object is served over either standard transport. Choosing
the transport is a command-line flag, never a code change:

    python -m workbench.server --transport stdio
    python -m workbench.server --transport http --host 127.0.0.1 --port 8765

On stdio this process is normally *launched by a client*; it then talks
JSON-RPC over its own stdin/stdout. Do not print anything to stdout here.
"""

from __future__ import annotations

import argparse
import sys

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH, DEFAULT_SERVER_PORT
from workbench.netutil import warn_if_exposed
from workbench.server.app import build_server


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m workbench.server",
        description="Run the MCP Workbench glossary server.",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="stdio: speak MCP over stdin/stdout (the client launches us). "
        "http: serve Streamable HTTP on --host/--port.",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"HTTP bind address (default {DEFAULT_HOST}).")
    parser.add_argument("--port", type=int, default=DEFAULT_SERVER_PORT, help=f"HTTP port (default {DEFAULT_SERVER_PORT}).")
    parser.add_argument("--path", default=DEFAULT_MCP_PATH, help=f"HTTP endpoint path (default {DEFAULT_MCP_PATH}).")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    # The transport label is what server_status reports back to clients.
    server = build_server(transport=args.transport)

    if args.transport == "stdio":
        # Blocks until the client closes our stdin.
        server.run(transport="stdio")
        return

    warn_if_exposed(args.host, "The MCP server")
    print(
        f"MCP Workbench server: Streamable HTTP on http://{args.host}:{args.port}{args.path}",
        file=sys.stderr,
        flush=True,
    )
    # host/port/path are transport options, so they go to run(), not MCPServer().
    # On a loopback host the SDK also turns on DNS-rebinding protection.
    server.run(
        transport="streamable-http",
        host=args.host,
        port=args.port,
        streamable_http_path=args.path,
    )


if __name__ == "__main__":
    main()
