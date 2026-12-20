"""A wiretap for MCP transports.

How the hook works
------------------
In SDK v2 a *transport* is any async context manager that yields a
``(read_stream, write_stream)`` pair of ``SessionMessage`` streams, and
``mcp.Client`` accepts any such object. So we do not patch the SDK: we wrap
the SDK's own transport (``stdio_client`` or ``streamable_http_client``) in
another transport that sits between it and the ``Client``::

    Client  <->  [wiretap: record + forward]  <->  SDK transport  <->  server

Two small "pump" tasks forward messages in each direction and record a copy.
The SDK still builds and parses every JSON-RPC message; we only observe them.

Seeing HTTP headers
-------------------
The message streams carry JSON-RPC only, not HTTP details. Options to see
the status code and the ``MCP-Protocol-Version`` / ``Mcp-Method`` /
``Mcp-Name`` headers were:

1. A proxy server between client and server (heavy, a second hop).
2. Server-side Starlette middleware (only sees the server's view, and only
   for servers we run ourselves).
3. A custom ``httpx2`` transport class (works, but more code).
4. ``httpx2`` **event hooks** on an ``AsyncClient`` we pass to
   ``streamable_http_client(url, http_client=...)``. The SDK documents this
   way of customising its HTTP client, and the hooks see every request
   (method, URL, headers, JSON body) and every response (status, headers).

We use option 4, the simplest. For HTTP, outgoing messages are recorded
by the request hook (so the record has the exact headers sent), and incoming
messages are recorded by the read pump and enriched with the status and
headers the response hook saw for the same JSON-RPC id.
"""

from __future__ import annotations

import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TextIO

import anyio
import httpx2

from mcp import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.message import SessionMessage

from workbench.trace.recorder import TraceRecorder, TransportName, extract_mcp_headers

# The same timeouts the SDK uses for the client it builds itself: 30 s for
# connect/write/pool and 300 s for reads, because a response may stream.
HTTP_TIMEOUT = httpx2.Timeout(30.0, read=300.0)


def _to_json(message: SessionMessage) -> dict[str, Any]:
    """Serialise a SessionMessage exactly as it appears on the wire (camelCase)."""
    return message.message.model_dump(by_alias=True, mode="json", exclude_unset=True)


@asynccontextmanager
async def wiretap(
    inner: Any,
    recorder: TraceRecorder,
    transport: TransportName,
    *,
    record_outgoing: bool = True,
    http_correlator: "HttpCorrelator | None" = None,
) -> AsyncIterator[tuple[Any, Any]]:
    """Wrap an SDK transport and record every message that passes through.

    ``inner`` is the SDK transport (an async context manager yielding
    ``(read, write)``). We yield our own ``(read, write)`` pair to the Client.
    """
    async with inner as (server_read, server_write):
        # Streams the Client will use. Capacity 0 = hand-to-hand, no buffering,
        # so ordering in the trace matches ordering on the wire.
        to_server_send, to_server_recv = anyio.create_memory_object_stream[SessionMessage](0)
        to_client_send, to_client_recv = anyio.create_memory_object_stream[SessionMessage | Exception](0)

        async def pump_client_to_server() -> None:
            async with to_server_recv:
                async for message in to_server_recv:
                    if record_outgoing:
                        recorder.record(direction="client->server", transport=transport, payload=_to_json(message))
                    await server_write.send(message)

        async def pump_server_to_client() -> None:
            async with to_client_send:
                async for item in server_read:
                    if isinstance(item, Exception):
                        # Transports report broken streams as Exception items.
                        recorder.record(
                            direction="server->client",
                            transport=transport,
                            payload=None,
                            kind="transport-error",
                            note=f"{type(item).__name__}: {item}",
                        )
                    else:
                        payload = _to_json(item)
                        http = http_correlator.pop_response(payload.get("id")) if http_correlator else None
                        recorder.record(direction="server->client", transport=transport, payload=payload, http=http)
                    await to_client_send.send(item)

        async with anyio.create_task_group() as tg:
            tg.start_soon(pump_client_to_server)
            tg.start_soon(pump_server_to_client)
            try:
                yield to_client_recv, to_server_send
            finally:
                # Closing our write side lets the outgoing pump finish; the
                # inner transport then shuts down when its context exits.
                await to_server_send.aclose()
                tg.cancel_scope.cancel()


class HttpCorrelator:
    """httpx2 event hooks that capture HTTP details of each MCP POST.

    * ``on_request``  records the outgoing JSON-RPC message with its headers.
    * ``on_response`` remembers status + headers by JSON-RPC id, so the read
      pump can attach them to the matching incoming message. A response to a
      *notification* (HTTP 202, no body) has no JSON-RPC reply at all, so it
      is recorded directly as an ``http-ack`` record.
    """

    def __init__(self, recorder: TraceRecorder) -> None:
        self.recorder = recorder
        self._pending: dict[Any, dict[str, Any]] = {}

    @staticmethod
    def _body(request: httpx2.Request) -> dict[str, Any] | None:
        try:
            data = json.loads(request.content or b"null")
        except (ValueError, httpx2.RequestNotRead):
            return None
        return data if isinstance(data, dict) else None

    async def on_request(self, request: httpx2.Request) -> None:
        body = self._body(request)
        if body is None:
            return  # e.g. a DELETE that ends a legacy session: no JSON-RPC body.
        headers = dict(request.headers)
        self.recorder.record(
            direction="client->server",
            transport="http",
            payload=body,
            http={
                "method": request.method,
                "url": str(request.url),
                "status": None,
                "request_headers": _redact(headers),
                "response_headers": None,
                "mcp_headers": extract_mcp_headers(headers),
            },
        )

    async def on_response(self, response: httpx2.Response) -> None:
        request = response.request
        body = self._body(request)
        if body is None:
            return
        req_headers = dict(request.headers)
        http = {
            "method": request.method,
            "url": str(request.url),
            "status": response.status_code,
            "request_headers": _redact(req_headers),
            "response_headers": dict(response.headers),
            "mcp_headers": extract_mcp_headers(req_headers),
        }
        if "id" in body and "method" in body:
            # A request: its JSON-RPC reply will come through the read pump.
            self._pending[body["id"]] = http
        else:
            # A notification (or a client response): the server just acknowledges.
            self.recorder.record(
                direction="server->client",
                transport="http",
                payload=None,
                http=http,
                kind="http-ack",
                note=f"HTTP {response.status_code} acknowledgement of {body.get('method', 'message')}",
            )

    def pop_response(self, msg_id: Any) -> dict[str, Any] | None:
        if msg_id is None:
            return None
        return self._pending.pop(msg_id, None)


def _redact(headers: dict[str, str]) -> dict[str, str]:
    """Never write credentials into a trace file."""
    # The scenario's request signatures (slice 4a) are credentials too.
    secret = {"authorization", "cookie", "proxy-authorization",
              "x-workbench-signature", "x-workbench-gateway-signature"}
    return {k: ("<redacted>" if k.lower() in secret else v) for k, v in headers.items()}


# ---------------------------------------------------------------------------
# Ready-made traced transports
# ---------------------------------------------------------------------------


def stdio_server_parameters(
    module: str = "workbench.server",
    extra_args: list[str] | None = None,
) -> StdioServerParameters:
    """Describe how to launch our server as a stdio subprocess.

    ``sys.executable`` is the Python running *this* process (the venv's
    interpreter), so the child gets the same packages on Windows and Linux.
    The SDK passes the child only an allow-listed environment, so we add
    ``PYTHONIOENCODING`` (UTF-8 on Windows consoles) and ``PYTHONPATH`` (so
    the package imports even if it was not pip-installed).
    """
    project_root = Path(__file__).resolve().parents[2]
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", module, "--transport", "stdio", *(extra_args or [])],
        env={"PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(project_root)},
        cwd=str(project_root),
    )


@asynccontextmanager
async def traced_stdio(
    recorder: TraceRecorder,
    params: StdioServerParameters | None = None,
    errlog: TextIO = sys.stderr,
) -> AsyncIterator[tuple[Any, Any]]:
    """A stdio transport whose traffic is recorded. Pass the result to ``Client``."""
    inner = stdio_client(params or stdio_server_parameters(), errlog=errlog)
    async with wiretap(inner, recorder, "stdio") as streams:
        yield streams


@asynccontextmanager
async def traced_http(recorder: TraceRecorder, url: str, signer: Any = None) -> AsyncIterator[tuple[Any, Any]]:
    """A Streamable HTTP transport whose traffic and headers are recorded.

    ``signer`` is an optional httpx2 request hook that adds identity headers
    (the scenario's slice 4a). It runs first, so the trace shows the headers
    exactly as sent, with the signature redacted.
    """
    correlator = HttpCorrelator(recorder)
    request_hooks = [signer, correlator.on_request] if signer else [correlator.on_request]
    async with httpx2.AsyncClient(
        timeout=HTTP_TIMEOUT,
        event_hooks={"request": request_hooks, "response": [correlator.on_response]},
    ) as http_client:
        inner = streamable_http_client(url, http_client=http_client)
        # Outgoing messages are recorded by the request hook (with headers),
        # so the pump must not record them a second time.
        async with wiretap(inner, recorder, "http", record_outgoing=False, http_correlator=correlator) as streams:
            yield streams
