"""Join the trace files of every agent into one chain of hops.

Each participant (the HOST and each directorate) records the calls *it makes*
in its own trace directory. Every ``tools/call`` carries the run's correlation
ID in ``_meta``, so filtering all files by that ID and sorting by time gives
the whole conversation: who called whom, which tool, and whether it failed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from workbench.scenario import CORRELATION_KEY


def collect_hops(run_dir: Path, correlation_id: str, url_to_role: dict[str, str]) -> list[dict[str, Any]]:
    """Return every tools/call hop for ``correlation_id``, oldest first."""
    hops: list[dict[str, Any]] = []
    for caller_dir in sorted(p for p in run_dir.iterdir() if p.is_dir()):
        for path in sorted(caller_dir.glob("*.jsonl")):
            records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            for i, rec in enumerate(records):
                if rec["kind"] != "request" or rec["method"] != "tools/call" or rec["direction"] != "client->server":
                    continue
                params = rec["payload"].get("params", {})
                if (params.get("_meta") or {}).get(CORRELATION_KEY) != correlation_id:
                    continue
                url = (rec.get("http") or {}).get("url", "")
                response = next(
                    (r for r in records[i + 1:] if r["direction"] == "server->client" and r["id"] == rec["id"] and r["kind"] in ("response", "error")),
                    None,
                )
                is_error = bool(response and (response["kind"] == "error" or response["payload"].get("result", {}).get("isError")))
                hops.append({
                    "ts": rec["ts"],
                    "from": caller_dir.name,
                    "to": url_to_role.get(url, url),
                    "tool": params.get("name"),
                    "arguments": params.get("arguments", {}),
                    "mcp_name_header": ((rec.get("http") or {}).get("mcp_headers") or {}).get("Mcp-Name"),
                    "status": (response or {}).get("http", {}).get("status") if response else None,
                    "is_error": is_error,
                })
    hops.sort(key=lambda h: h["ts"])
    return hops


def render_hops(hops: list[dict[str, Any]]) -> str:
    """A plain-text table of hops, with indentation showing who called whom."""
    lines = [f"{'#':>3}  {'from':<5} -> {'to':<4}  tool"]
    depth = {"HOST": 0}
    for n, hop in enumerate(hops, 1):
        level = depth.get(hop["from"], 1)
        depth[hop["to"]] = level + 1
        args = ", ".join(f"{k}={v}" for k, v in hop["arguments"].items() if k != "reason" and k != "rationale")
        flag = "  [tool error]" if hop["is_error"] else ""
        lines.append(f"{n:>3}  {hop['from']:<5} -> {hop['to']:<4}  {'  ' * level}{hop['tool']}({args}){flag}")
    return "\n".join(lines)
