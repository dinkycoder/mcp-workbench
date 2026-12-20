"""Slice 4a: the policy gateway, one checkpoint in front of every agent.

All agent traffic goes to ``http://127.0.0.1:8800/<ROLE>/mcp``. For each
request the gateway:

1. verifies the caller's signature (``identity.py``): who is calling;
2. reads the body's JSON-RPC method and tool name and checks they match the
   ``Mcp-Method`` and ``Mcp-Name`` headers. Those headers exist so that
   infrastructure like this can route and filter *without* parsing bodies;
   a gateway that trusted them blindly could be fooled by a caller that says
   one thing in the header and does another in the body;
3. checks that ``callerAgent`` in ``_meta`` is the signed caller (no
   impersonation inside the message);
4. applies the access policy (``acl.py``), default deny;
5. forwards the request unchanged, adding its own countersignature, and
   streams the response back unchanged.

A refusal is a plain HTTP 403 with a short JSON reason: the gateway never
builds or rewrites JSON-RPC. Every decision, allowed or refused, is appended
to ``decisions.jsonl`` in its trace directory (no keys, no signatures), and
the hop table and the Scenario tab show refusals from there.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from workbench.scenario import CALLER_KEY, CORRELATION_KEY, MARKING
from workbench.scenario.acl import check
from workbench.trace.recorder import utc_timestamp
from workbench.scenario.identity import (
    AGENT_HEADER,
    GATEWAY,
    GATEWAY_SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    gateway_sign,
    verify_caller,
)

# Headers that describe one HTTP hop and must not be copied to the next.
HOP_BY_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "te", "upgrade",
              "proxy-authorization", "proxy-connection"}


def _jsonrpc_fields(body: bytes) -> tuple[str | None, str | None, dict[str, Any]]:
    """(method, tool name, _meta) from a JSON-RPC body; Nones if it is not one."""
    try:
        data = json.loads(body or b"null")
    except ValueError:
        return None, None, {}
    if not isinstance(data, dict):
        return None, None, {}
    params = data.get("params") if isinstance(data.get("params"), dict) else {}
    tool = params.get("name") if data.get("method") == "tools/call" else None
    return data.get("method"), tool, params.get("_meta") or {}


def build_gateway(agent_urls: dict[str, str], keys: dict[str, bytes], trace_dir: Path | None) -> Starlette:
    """The gateway app. ``agent_urls`` are the agents' own (loopback) URLs."""
    log_path = trace_dir / "decisions.jsonl" if trace_dir else None
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
    state: dict[str, httpx2.AsyncClient] = {}

    def record(entry: dict[str, Any]) -> None:
        if log_path is None:
            return
        entry = {"ts": utc_timestamp(), "marking": MARKING, **entry}
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def refuse(status: int, reason: str, entry: dict[str, Any]) -> Response:
        record({**entry, "allowed": False, "status": status, "reason": reason})
        return JSONResponse({"error": reason, "refused_by": "gateway"}, status_code=status)

    async def forward(request: Request) -> Response:
        target = request.path_params["role"]
        body = await request.body()
        headers = {k.lower(): v for k, v in request.headers.items()}
        method, tool, meta = _jsonrpc_fields(body)
        entry = {"caller": headers.get(AGENT_HEADER.lower()) or "UNSIGNED", "target": target,
                 "method": method, "tool": tool, "correlation_id": meta.get(CORRELATION_KEY)}
        if target not in agent_urls:
            return refuse(404, f"no agent {target!r} behind this gateway", entry)

        # 1. Who is calling?
        caller, why = verify_caller(keys, headers, request.method, request.url.path, body)
        if caller is None:
            return refuse(403, f"identity: {why}", entry)
        # 2. Do the routing headers tell the truth about the body?
        if method is not None:
            if headers.get("mcp-method") != method:
                return refuse(403, f"header mismatch: Mcp-Method {headers.get('mcp-method')!r} but body says {method!r}", entry)
            if tool is not None and headers.get("mcp-name") != tool:
                return refuse(403, f"header mismatch: Mcp-Name {headers.get('mcp-name')!r} but body calls {tool!r}", entry)
        # 3. No impersonation inside the message.
        claimed = meta.get(CALLER_KEY)
        if claimed is not None and claimed != caller:
            return refuse(403, f"identity: _meta says {claimed!r} but the request is signed by {caller}", entry)
        # 4. Is this caller allowed this call?
        if method is not None and (why := check(caller, target, method, tool, meta)):
            return refuse(403, why, entry)

        # 5. Forward unchanged, countersigned; stream the answer back unchanged.
        out_headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
        upstream_path = httpx2.URL(agent_urls[target]).path
        out_headers[GATEWAY_SIGNATURE_HEADER] = gateway_sign(
            keys[GATEWAY], caller, headers.get(TIMESTAMP_HEADER.lower(), ""), request.method, upstream_path, body)
        client = state["client"]
        upstream = await client.send(
            client.build_request(request.method, agent_urls[target], headers=out_headers, content=body), stream=True)
        if method is not None:
            record({**entry, "caller": caller, "allowed": True, "status": upstream.status_code, "reason": "allowed"})
        passthrough = {k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP}
        return StreamingResponse(upstream.aiter_raw(), status_code=upstream.status_code, headers=passthrough,
                                 background=BackgroundTask(upstream.aclose))

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with httpx2.AsyncClient(timeout=httpx2.Timeout(30.0, read=300.0)) as client:
            state["client"] = client
            yield

    return Starlette(routes=[Route("/{role}/mcp", forward, methods=["GET", "POST", "DELETE"])], lifespan=lifespan)

