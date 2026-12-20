"""The workbench web UI: a tiny MCP *host*.

In MCP terms this process is the **host**: it owns an MCP **client**, decides
which server to connect to, and shows a human what happens. The browser page
is only a view; every MCP message is sent by the Python ``mcp.Client`` here,
through the trace wiretap, so the trace pane shows the real protocol.

HTTP API (JSON in, JSON out; all served from 127.0.0.1 by default)::

    GET  /                      the single-page UI
    GET  /api/status            connection + local server state
    POST /api/connect           {"transport": "stdio"|"http", "url": "..."}
    POST /api/disconnect
    GET  /api/tools             tools/list
    POST /api/call              {"name": "...", "arguments": {...}}  -> tools/call
    GET  /api/trace?since=N     trace records with seq > N
    POST /api/trace/clear
    GET  /api/trace/export      the ring buffer as a .jsonl download
    POST /api/server/start      {"port": 8765}  start a local Streamable HTTP server
    POST /api/server/stop
    GET  /api/scenario?since=N  synthetic J2-J6 scenario: status, narrative, live hops, pending decision
    POST /api/scenario/start    {"ports", "driver": "scripted"|"model", "gateway": bool, "probe": bool}  (all optional)
    POST /api/scenario/decide   {"decision": "approve"|"reject"|"skip", "approver": "..."}
    POST /api/scenario/stop     stop the run and the agents

No assets are loaded from the network: the page, CSS and JS are served from
``workbench/ui/static``.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import webbrowser
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from mcp import MCPError

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH, DEFAULT_SERVER_PORT, DEFAULT_UI_PORT, PROTOCOL_VERSION
from workbench.client.connection import LiveConnection, result_to_dict, tool_to_dict
from workbench.netutil import is_loopback, port_is_open, warn_if_exposed
from workbench.trace import TraceRecorder

STATIC_DIR = Path(__file__).with_name("static")
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class LocalServer:
    """A Streamable HTTP MCP server started by the UI as a child process.

    Running it as a separate process (rather than inside the UI) mirrors a
    real deployment: the client reaches it only over HTTP.
    """

    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.port: int | None = None

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    @property
    def url(self) -> str | None:
        return f"http://127.0.0.1:{self.port}{DEFAULT_MCP_PATH}" if self.port else None

    async def start(self, port: int) -> str:
        if self.running:
            if self.port == port:
                return self.url or ""
            self.stop()
        if port_is_open("127.0.0.1", port):
            raise RuntimeError(
                f"Port {port} is already in use. If an MCP Workbench server is already running "
                f"there, just connect to http://127.0.0.1:{port}{DEFAULT_MCP_PATH}; otherwise pick another port."
            )
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(PROJECT_ROOT)}
        self.process = subprocess.Popen(
            [sys.executable, "-m", "workbench.server", "--transport", "http", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(PROJECT_ROOT),
            env=env,
        )
        self.port = port
        # Wait (up to 15 s) for uvicorn to accept connections.
        with anyio.move_on_after(15):
            while not port_is_open("127.0.0.1", port):
                if self.process.poll() is not None:
                    break
                await anyio.sleep(0.1)
        if not port_is_open("127.0.0.1", port):
            self.stop()
            raise RuntimeError(f"The local MCP server did not start on port {port}; see the console for errors.")
        return self.url or ""

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None
        self.port = None


class WorkbenchState:
    """Everything the UI process remembers between requests."""

    def __init__(self, recorder: TraceRecorder) -> None:
        self.recorder = recorder
        self.connection: LiveConnection | None = None
        self.local_server = LocalServer()
        self._scenario: Any = None  # ScenarioRunner, created on first use
        self.task_group: anyio.abc.TaskGroup | None = None
        self.lock = anyio.Lock()  # one connect/disconnect at a time

    def scenario(self) -> Any:
        """The scenario runner. Imported lazily: the core workbench does not
        depend on the scenario package (it is built later, in its own stage)."""
        if self._scenario is None:
            from workbench.scenario.runner import ScenarioRunner

            self._scenario = ScenarioRunner()
        return self._scenario

    def status(self) -> dict[str, Any]:
        conn = self.connection
        client = conn.client if conn else None
        info = client.server_info if client else None
        return {
            "connected": client is not None,
            "transport": conn.transport if conn else None,
            "url": conn.url if conn else None,
            "protocol_version": client.protocol_version if client else None,
            "target_protocol_version": PROTOCOL_VERSION,
            "server_info": info.model_dump(mode="json", exclude_none=True) if info else None,
            "instructions": client.instructions if client else None,
            "error": conn.error if conn else None,
            "local_server": {"running": self.local_server.running, "url": self.local_server.url},
            "trace_file": str(self.recorder.file_path) if self.recorder.file_path else None,
        }

    async def disconnect(self) -> None:
        if self.connection is not None:
            await self.connection.close()
            self.connection = None


def _error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def _json_body(request: Request) -> dict[str, Any]:
    """Parse a JSON object body. Requiring application/json is also a CSRF guard:
    a foreign web page cannot send that content type cross-origin without a
    CORS preflight, which this app never approves."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise ValueError("Requests must use Content-Type: application/json")
    body = await request.json()
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object")
    return body


def build_app(recorder: TraceRecorder | None = None, *, allowed_hosts: list[str] | None = None) -> Starlette:
    """Create the UI's Starlette application."""
    state = WorkbenchState(recorder or TraceRecorder())

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        # One task group for the life of the UI: it owns the live MCP connection.
        async with anyio.create_task_group() as tg:
            state.task_group = tg
            try:
                yield
            finally:
                await state.disconnect()
                state.local_server.stop()
                if state._scenario is not None:
                    await state._scenario.stop()
                tg.cancel_scope.cancel()

    async def index(request: Request) -> Response:
        return FileResponse(STATIC_DIR / "index.html")

    async def status(request: Request) -> Response:
        return JSONResponse(state.status())

    async def connect(request: Request) -> Response:
        try:
            body = await _json_body(request)
        except ValueError as exc:
            return _error(str(exc))
        transport = body.get("transport")
        url = (body.get("url") or "").strip() or None
        if transport not in ("stdio", "http"):
            return _error("transport must be 'stdio' or 'http'")
        if transport == "http" and not url:
            return _error("Enter the server URL, e.g. http://127.0.0.1:8765/mcp")
        async with state.lock:
            await state.disconnect()
            assert state.task_group is not None
            conn = LiveConnection(transport=transport, recorder=state.recorder, url=url if transport == "http" else None)
            state.connection = conn
            try:
                client = await conn.open(state.task_group)
                tools = await client.list_tools()
            except Exception as exc:  # noqa: BLE001 - shown to the user
                message = conn.error or f"{type(exc).__name__}: {exc}"
                await state.disconnect()
                return _error(f"Could not connect: {message}", 502)
        return JSONResponse({**state.status(), "tools": [tool_to_dict(t) for t in tools.tools]})

    async def disconnect(request: Request) -> Response:
        async with state.lock:
            await state.disconnect()
        return JSONResponse(state.status())

    def _client_or_error() -> Any:
        conn = state.connection
        return conn.client if conn and conn.client else None

    async def tools(request: Request) -> Response:
        client = _client_or_error()
        if client is None:
            return _error("Not connected", 409)
        try:
            result = await client.list_tools()
        except MCPError as exc:
            return _error(f"tools/list failed: {exc}", 502)
        return JSONResponse({"tools": [tool_to_dict(t) for t in result.tools]})

    async def call(request: Request) -> Response:
        client = _client_or_error()
        if client is None:
            return _error("Not connected", 409)
        try:
            body = await _json_body(request)
        except ValueError as exc:
            return _error(str(exc))
        name = body.get("name")
        arguments = body.get("arguments", {})
        if not isinstance(name, str) or not name:
            return _error("'name' is required")
        if not isinstance(arguments, dict):
            return _error("'arguments' must be a JSON object")
        try:
            result = await client.call_tool(name, arguments)
        except MCPError as exc:
            # A JSON-RPC error: the request itself was rejected.
            return _error(f"JSON-RPC error {exc.error.code}: {exc.error.message}", 502)
        except Exception as exc:  # noqa: BLE001 - e.g. output schema validation
            return _error(f"{type(exc).__name__}: {exc}", 502)
        return JSONResponse({"result": result_to_dict(result)})

    async def trace(request: Request) -> Response:
        try:
            since = int(request.query_params.get("since", "0"))
        except ValueError:
            since = 0
        return JSONResponse({"records": state.recorder.snapshot(since), "last_seq": state.recorder.last_seq})

    async def trace_clear(request: Request) -> Response:
        state.recorder.clear()
        return JSONResponse({"cleared": True, "last_seq": state.recorder.last_seq})

    async def trace_export(request: Request) -> Response:
        return Response(
            state.recorder.export_jsonl(),
            media_type="application/x-ndjson",
            headers={"Content-Disposition": 'attachment; filename="mcp-trace.jsonl"'},
        )

    async def server_start(request: Request) -> Response:
        try:
            body = await _json_body(request)
            port = int(body.get("port") or DEFAULT_SERVER_PORT)
            if not 1 <= port <= 65535:
                raise ValueError("port must be between 1 and 65535")
        except ValueError as exc:
            return _error(str(exc))
        try:
            url = await state.local_server.start(port)
        except RuntimeError as exc:
            return _error(str(exc), 409)
        return JSONResponse({**state.status(), "url": url})

    async def server_stop(request: Request) -> Response:
        state.local_server.stop()
        return JSONResponse(state.status())

    def _runner() -> Any:
        try:
            return state.scenario()
        except ImportError:
            return None

    no_scenario = "The scenario package (workbench.scenario) is not installed."

    async def scenario_state(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        try:
            since = int(request.query_params.get("since", "0"))
        except ValueError:
            since = 0
        return JSONResponse(runner.snapshot(since))

    async def scenario_start(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        from workbench.scenario import ROLES

        try:
            body = await _json_body(request)
            raw = body.get("ports") or {}
            if not isinstance(raw, dict) or not set(raw) <= set(ROLES):
                raise ValueError(f"ports must map {', '.join(ROLES)} to port numbers")
            ports = {role: int(port) for role, port in raw.items()}
            if not all(1 <= p <= 65535 for p in ports.values()):
                raise ValueError("ports must be between 1 and 65535")
            driver = body.get("driver") or "scripted"
            if driver not in ("scripted", "model"):
                raise ValueError("driver must be scripted or model")
            gateway, probe = body.get("gateway", True), body.get("probe", False)
            if not isinstance(gateway, bool) or not isinstance(probe, bool):
                raise ValueError("gateway and probe must be true or false")
        except (ValueError, TypeError) as exc:
            return _error(str(exc))
        assert state.task_group is not None
        try:
            await runner.start(state.task_group, ports, driver=driver, gateway=gateway, probe=probe)
        except ValueError as exc:  # includes a bad model configuration
            return _error(str(exc))
        except RuntimeError as exc:
            return _error(str(exc), 409)
        return JSONResponse(runner.snapshot())

    async def scenario_decide(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        try:
            body = await _json_body(request)
            runner.decide(str(body.get("decision", "")), str(body.get("approver", "")))
        except ValueError as exc:
            return _error(str(exc))
        except RuntimeError as exc:
            return _error(str(exc), 409)
        return JSONResponse(runner.snapshot())

    async def scenario_stop(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        try:
            await _json_body(request)
        except ValueError as exc:
            return _error(str(exc))
        await runner.stop()
        return JSONResponse(runner.snapshot())

    routes = [
        Route("/", index),
        Route("/api/status", status),
        Route("/api/connect", connect, methods=["POST"]),
        Route("/api/disconnect", disconnect, methods=["POST"]),
        Route("/api/tools", tools),
        Route("/api/call", call, methods=["POST"]),
        Route("/api/trace", trace),
        Route("/api/trace/clear", trace_clear, methods=["POST"]),
        Route("/api/trace/export", trace_export),
        Route("/api/server/start", server_start, methods=["POST"]),
        Route("/api/server/stop", server_stop, methods=["POST"]),
        Route("/api/scenario", scenario_state),
        Route("/api/scenario/start", scenario_start, methods=["POST"]),
        Route("/api/scenario/decide", scenario_decide, methods=["POST"]),
        Route("/api/scenario/stop", scenario_stop, methods=["POST"]),
        Mount("/static", app=StaticFiles(directory=STATIC_DIR), name="static"),
    ]
    middleware = []
    if allowed_hosts:
        # DNS-rebinding guard: only answer requests addressed to these hosts.
        middleware.append(Middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts))
    app = Starlette(routes=routes, middleware=middleware, lifespan=lifespan)
    app.state.workbench = state
    return app


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m workbench", description="Start the MCP Workbench UI.")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"UI bind address (default {DEFAULT_HOST}).")
    parser.add_argument("--port", type=int, default=DEFAULT_UI_PORT, help=f"UI port (default {DEFAULT_UI_PORT}).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser window.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    warn_if_exposed(args.host, "The MCP Workbench UI (which can start processes)")
    if port_is_open("127.0.0.1", args.port) and is_loopback(args.host):
        print(f"Port {args.port} is already in use. Is the workbench already running? Try --port.", file=sys.stderr)
        sys.exit(1)
    allowed = ["127.0.0.1", "localhost", "[::1]"] if is_loopback(args.host) else None
    app = build_app(allowed_hosts=allowed)
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}/"
    print(f"MCP Workbench UI: {url}  (Ctrl+C to stop)", flush=True)
    print(f"Default local MCP server port: {DEFAULT_SERVER_PORT}", flush=True)
    if not args.no_browser:
        # Opens the local default browser; no network access involved.
        webbrowser.open(url)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
