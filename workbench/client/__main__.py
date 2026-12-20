"""Command line MCP client: ``python -m workbench.client``.

Examples (PowerShell or bash)::

    python -m workbench.client --transport stdio tools
    python -m workbench.client --transport stdio call define_mcp_term "{\\"term\\": \\"tools/call\\"}"
    python -m workbench.client --transport http --url http://127.0.0.1:8765/mcp call define_mcp_term --term host
    python -m workbench.client --transport stdio --trace call define_mcp_term --term _meta

With ``--trace`` every protocol message is printed as it crosses the wire.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import anyio

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH, DEFAULT_SERVER_PORT
from workbench.client.connection import connect, result_to_dict, tool_to_dict
from workbench.trace import TraceRecord, TraceRecorder

DEFAULT_URL = f"http://{DEFAULT_HOST}:{DEFAULT_SERVER_PORT}{DEFAULT_MCP_PATH}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m workbench.client", description="Talk to an MCP server.")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--url", default=DEFAULT_URL, help=f"Server URL for --transport http (default {DEFAULT_URL}).")
    parser.add_argument("--trace", action="store_true", help="Print every protocol message.")
    parser.add_argument("--no-trace-file", action="store_true", help="Do not write traces/<timestamp>.jsonl.")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("info", help="Connect and show the negotiated protocol version (default).")
    sub.add_parser("tools", help="List the server's tools (tools/list).")
    call = sub.add_parser("call", help="Call a tool (tools/call).")
    call.add_argument("name", help="Tool name, e.g. define_mcp_term")
    call.add_argument("arguments", nargs="?", default=None, help="Arguments as a JSON object.")
    call.add_argument("--term", help="Shortcut for define_mcp_term: same as '{\"term\": TERM}'.")
    return parser.parse_args(argv)


def print_trace_line(record: TraceRecord) -> None:
    """One compact line per message, then the raw JSON indented underneath."""
    arrow = "-->" if record["direction"] == "client->server" else "<--"
    label = record["method"] or ""
    rid = f" id={record['id']}" if record["id"] is not None else ""
    http = record.get("http") or {}
    status = f" HTTP {http['status']}" if http.get("status") else ""
    headers = " ".join(f"{k}: {v}" for k, v in (http.get("mcp_headers") or {}).items())
    print(f"[{record['seq']:>3}] {arrow} {record['transport']:<5} {record['kind']:<12} {label}{rid}{status}", file=sys.stderr)
    if headers and record["direction"] == "client->server":
        print(f"      headers: {headers}", file=sys.stderr)
    if record.get("payload"):
        text = json.dumps(record["payload"], indent=2, ensure_ascii=False)
        print("      " + text.replace("\n", "\n      "), file=sys.stderr)
    if record.get("note"):
        print(f"      note: {record['note']}", file=sys.stderr)


async def run(args: argparse.Namespace) -> int:
    recorder = TraceRecorder(trace_dir=None) if args.no_trace_file else TraceRecorder()
    if args.trace:
        recorder.add_listener(print_trace_line)

    async with connect(args.transport, recorder, url=args.url) as client:
        info = client.server_info
        print(f"Connected over {args.transport}. Negotiated protocol version: {client.protocol_version}")
        if info is not None:
            print(f"Server: {info.name} {info.version}")

        command = args.command or "info"
        if command == "tools":
            result = await client.list_tools()
            print(json.dumps([tool_to_dict(t) for t in result.tools], indent=2, ensure_ascii=False))
        elif command == "call":
            arguments: dict[str, Any] = json.loads(args.arguments) if args.arguments else {}
            if args.term is not None:
                arguments["term"] = args.term
            result = await client.call_tool(args.name, arguments)
            print(json.dumps(result_to_dict(result), indent=2, ensure_ascii=False))
            if result.is_error:
                return 2

    if recorder.file_path is not None:
        print(f"Trace written to {recorder.file_path}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> None:
    sys.exit(anyio.run(run, parse_args(argv)))


if __name__ == "__main__":
    main()
