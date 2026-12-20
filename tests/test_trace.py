"""The trace must show what actually crossed the wire."""

from __future__ import annotations

import json

import pytest

from workbench import PROTOCOL_VERSION
from workbench.client import connect
from workbench.trace import TraceRecord, TraceRecorder


def _find(records: list[TraceRecord], **match: object) -> list[TraceRecord]:
    return [r for r in records if all(r.get(k) == v for k, v in match.items())]


@pytest.mark.anyio
async def test_http_tools_call_has_mcp_headers(http_server_url: str, recorder: TraceRecorder) -> None:
    async with connect("http", recorder, url=http_server_url) as client:
        await client.call_tool("define_mcp_term", {"term": "Mcp-Name"})

    records = recorder.snapshot()
    [request] = _find(records, direction="client->server", kind="request", method="tools/call")
    headers = request["http"]["mcp_headers"]
    assert headers["Mcp-Method"] == "tools/call"
    assert headers["Mcp-Name"] == "define_mcp_term"
    assert headers["MCP-Protocol-Version"] == PROTOCOL_VERSION
    assert request["protocol_version"] == PROTOCOL_VERSION
    assert request["transport"] == "http"
    # The same values are visible in the raw request headers (case-insensitive on the wire).
    raw = {k.lower(): v for k, v in request["http"]["request_headers"].items()}
    assert raw["mcp-method"] == "tools/call"

    [response] = _find(records, direction="server->client", kind="response", method="tools/call")
    assert response["id"] == request["id"]
    assert response["http"]["status"] == 200
    assert response["payload"]["result"]["resultType"] == "complete"


@pytest.mark.anyio
async def test_stdio_captures_both_directions(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        await client.list_tools()
        await client.call_tool("define_mcp_term", {"term": "stdio"})

    records = recorder.snapshot()
    assert all(r["transport"] == "stdio" and r["http"] is None for r in records)
    outgoing = _find(records, direction="client->server")
    incoming = _find(records, direction="server->client")
    assert outgoing and incoming
    for method in ("server/discover", "tools/list", "tools/call"):
        [req] = _find(outgoing, kind="request", method=method)
        [resp] = _find(incoming, kind="response", method=method)
        assert req["id"] == resp["id"]
        assert req["payload"]["jsonrpc"] == "2.0"
        assert req["protocol_version"] == PROTOCOL_VERSION
    # Every 2026-07-28 request carries the version in _meta.
    call = _find(outgoing, method="tools/call")[0]
    assert call["payload"]["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"] == PROTOCOL_VERSION


@pytest.mark.anyio
async def test_trace_file_is_jsonl(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        await client.list_tools()
    assert recorder.file_path is not None and recorder.file_path.exists()
    lines = recorder.file_path.read_text(encoding="utf-8").splitlines()
    parsed = [json.loads(line) for line in lines]
    assert [r["seq"] for r in parsed] == list(range(1, len(parsed) + 1))
    expected_keys = {"seq", "ts", "direction", "transport", "kind", "method", "id", "protocol_version", "payload", "http"}
    assert all(expected_keys <= r.keys() for r in parsed)


def test_ring_buffer_and_clear(tmp_path) -> None:
    rec = TraceRecorder(capacity=3, trace_dir=None)
    for i in range(5):
        rec.record(direction="client->server", transport="stdio", payload={"jsonrpc": "2.0", "method": "x", "id": i})
    assert [r["seq"] for r in rec.snapshot()] == [3, 4, 5]
    assert [r["seq"] for r in rec.snapshot(since=4)] == [5]
    rec.clear()
    assert rec.snapshot() == []
    assert rec.last_seq == 5


def test_classifies_message_shapes() -> None:
    rec = TraceRecorder(trace_dir=None)
    req = rec.record(direction="client->server", transport="stdio", payload={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    note = rec.record(direction="server->client", transport="stdio", payload={"jsonrpc": "2.0", "method": "notifications/progress"})
    resp = rec.record(direction="server->client", transport="stdio", payload={"jsonrpc": "2.0", "id": 1, "result": {}})
    err = rec.record(direction="server->client", transport="stdio", payload={"jsonrpc": "2.0", "id": 2, "error": {"code": -32601, "message": "x"}})
    assert (req["kind"], note["kind"], resp["kind"], err["kind"]) == ("request", "notification", "response", "error")
    assert resp["method"] == "tools/list"  # a response names the request it answers
