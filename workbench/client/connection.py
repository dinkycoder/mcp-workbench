"""Connecting an MCP client to the workbench server over either transport.

MCP concepts demonstrated here
------------------------------
* ``mcp.Client`` is v2's first-class client. ``async with Client(target)``
  *is* the connection lifecycle: entering it connects and negotiates the
  protocol version; leaving it disconnects (and, on stdio, stops the server).
* With the default ``mode="auto"`` the client sends one ``server/discover``
  request. A 2026-07-28 server answers it, and from then on every request
  carries the protocol version in ``_meta`` (no ``initialize`` handshake, no
  session). Against an older server the SDK falls back to ``initialize``.
* ``client.protocol_version`` reports what was negotiated.
* ``list_tools()`` sends ``tools/list``; ``call_tool()`` sends ``tools/call``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import anyio

from mcp import Client, StdioServerParameters
from mcp.types import CallToolResult, Implementation, Tool

from workbench import __version__
from workbench.trace import TraceRecorder, traced_http, traced_stdio

TransportChoice = Literal["stdio", "http"]

#: Sent in every request's _meta as io.modelcontextprotocol/clientInfo, so the
#: server (and the trace) can tell who is calling. Optional in 2026-07-28.
CLIENT_INFO = Implementation(name="mcp-workbench-client", version=__version__)


def make_transport(
    transport: TransportChoice,
    recorder: TraceRecorder,
    *,
    url: str | None = None,
    stdio_params: StdioServerParameters | None = None,
    signer: Any = None,
) -> Any:
    """Return a traced SDK transport for ``Client``. Nothing connects until ``async with``."""
    if transport == "stdio":
        return traced_stdio(recorder, stdio_params)
    if transport == "http":
        if not url:
            raise ValueError("The http transport needs a URL, e.g. http://127.0.0.1:8765/mcp")
        return traced_http(recorder, url, signer)
    raise ValueError(f"Unknown transport {transport!r}; use 'stdio' or 'http'.")


@asynccontextmanager
async def connect(
    transport: TransportChoice,
    recorder: TraceRecorder,
    *,
    url: str | None = None,
    stdio_params: StdioServerParameters | None = None,
    read_timeout_seconds: float = 30.0,
    signer: Any = None,
) -> AsyncIterator[Client]:
    """Open a traced MCP connection and yield the connected ``Client``.

    ``signer`` (HTTP only) signs each request; see ``workbench.scenario.identity``.
    """
    target = make_transport(transport, recorder, url=url, stdio_params=stdio_params, signer=signer)
    async with Client(target, client_info=CLIENT_INFO, read_timeout_seconds=read_timeout_seconds) as client:
        yield client


def result_to_dict(result: CallToolResult) -> dict[str, Any]:
    """A tool result as wire-format JSON (camelCase, as a learner sees in the trace)."""
    return result.model_dump(by_alias=True, mode="json", exclude_none=True)


def tool_to_dict(tool: Tool) -> dict[str, Any]:
    """A tool definition as wire-format JSON."""
    return tool.model_dump(by_alias=True, mode="json", exclude_none=True)


@dataclass
class LiveConnection:
    """Keeps one ``Client`` open across many UI requests.

    ``async with Client(...)`` must be entered and exited by the *same* task
    (anyio cancel scopes require it). A web UI, however, handles each button
    press in a different task. So a dedicated background task owns the
    ``async with`` block and simply waits until it is told to close, while
    request handlers call ``client.list_tools()`` / ``call_tool()`` on the
    already-connected client.
    """

    transport: TransportChoice
    recorder: TraceRecorder
    url: str | None = None
    stdio_params: StdioServerParameters | None = None
    client: Client | None = None
    error: str | None = None
    _ready: anyio.Event = field(default_factory=anyio.Event)
    _close: anyio.Event = field(default_factory=anyio.Event)
    _done: anyio.Event = field(default_factory=anyio.Event)

    async def _run(self) -> None:
        try:
            async with connect(
                self.transport, self.recorder, url=self.url, stdio_params=self.stdio_params
            ) as client:
                self.client = client
                self._ready.set()
                await self._close.wait()
        except BaseException as exc:  # noqa: BLE001 - report any failure to the UI
            self.error = _describe(exc)
            if not isinstance(exc, Exception):
                raise
        finally:
            self.client = None
            self._ready.set()
            self._done.set()

    async def open(self, task_group: anyio.abc.TaskGroup, timeout: float = 20.0) -> Client:
        """Start the owner task and wait until the client is connected."""
        task_group.start_soon(self._run)
        with anyio.fail_after(timeout):
            await self._ready.wait()
        if self.client is None:
            raise ConnectionError(self.error or "Connection failed")
        return self.client

    async def close(self, timeout: float = 10.0) -> None:
        """Ask the owner task to leave ``async with Client`` and wait for it."""
        self._close.set()
        with anyio.move_on_after(timeout):
            await self._done.wait()


def _describe(exc: BaseException) -> str:
    """Flatten (possibly grouped) exceptions into one readable line."""
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(_describe(e) for e in exc.exceptions)
    return f"{type(exc).__name__}: {exc}"
