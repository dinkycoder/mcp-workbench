"""server_status: identical code, different answers per transport.

These tests pin down the lesson the tool teaches:

* stdio: every connection launches a new server process, so the process ID
  changes and the call count starts again at 1.
* Streamable HTTP: every client reaches the same long-lived process, so the
  process ID stays the same and the call count keeps rising.
"""

from __future__ import annotations

from typing import Any

import pytest

from mcp import Client

from workbench.client import connect
from workbench.server.app import build_server
from workbench.trace import TraceRecorder

STATUS_KEYS = {"transport", "process_id", "started_at", "uptime_seconds", "tool_calls_served", "lifecycle"}


async def status_of(client: Client) -> dict[str, Any]:
    result = await client.call_tool("server_status", {})
    assert result.is_error is False
    assert result.structured_content is not None
    assert set(result.structured_content) == STATUS_KEYS
    return result.structured_content


@pytest.mark.anyio
async def test_status_schema_takes_no_arguments() -> None:
    async with Client(build_server()) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        tool = tools["server_status"]
        assert tool.input_schema.get("properties", {}) == {}
        assert tool.input_schema.get("required", []) == []
        assert tool.output_schema is not None
        assert tool.description and "stdio" in tool.description


@pytest.mark.anyio
async def test_status_counts_every_tool_call() -> None:
    async with Client(build_server()) as client:
        first = await status_of(client)
        assert first["transport"] == "in-memory"
        assert first["tool_calls_served"] == 1
        await client.call_tool("define_mcp_term", {"term": "host"})
        second = await status_of(client)
        assert second["tool_calls_served"] == 3
        assert second["process_id"] == first["process_id"]


@pytest.mark.anyio
async def test_stdio_each_connection_gets_a_new_process(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        first = await status_of(client)
        again = await status_of(client)
    async with connect("stdio", recorder) as client:
        second = await status_of(client)

    assert first["transport"] == "stdio"
    # Same connection: same process, count rises.
    assert again["process_id"] == first["process_id"]
    assert again["tool_calls_served"] == first["tool_calls_served"] + 1
    # New connection: new process, count starts again.
    assert second["process_id"] != first["process_id"]
    assert first["tool_calls_served"] == 1
    assert second["tool_calls_served"] == 1


@pytest.mark.anyio
async def test_http_clients_share_one_process(http_server_url: str, recorder: TraceRecorder) -> None:
    async with connect("http", recorder, url=http_server_url) as client:
        first = await status_of(client)
    # A separate client, after the first one disconnected.
    async with connect("http", recorder, url=http_server_url) as other:
        second = await status_of(other)

    assert first["transport"] == second["transport"] == "http"
    assert second["process_id"] == first["process_id"]
    assert second["started_at"] == first["started_at"]
    # Other tests may share this server, so only require that the count kept rising.
    assert second["tool_calls_served"] > first["tool_calls_served"]
