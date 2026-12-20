"""Smoke test of the UI's JSON API, driving a real stdio connection."""

from __future__ import annotations

from collections.abc import Iterator

import httpx2
import pytest

from tests.conftest import start_process, stop_process
from workbench.netutil import find_free_port, is_loopback


@pytest.fixture(scope="module")
def ui_url() -> Iterator[str]:
    port = find_free_port()
    proc = start_process(["-m", "workbench", "--no-browser", "--port", str(port)], port)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        stop_process(proc)


def test_ui_page_and_api(ui_url: str) -> None:
    with httpx2.Client(base_url=ui_url, timeout=30) as http:
        page = http.get("/")
        assert page.status_code == 200
        assert "MCP Workbench" in page.text
        assert "https://" not in page.text  # no remote assets

        connected = http.post("/api/connect", json={"transport": "stdio"}).json()
        assert connected["connected"] is True
        assert connected["protocol_version"] == "2026-07-28"
        assert [t["name"] for t in connected["tools"]] == ["define_mcp_term", "server_status"]

        called = http.post("/api/call", json={"name": "define_mcp_term", "arguments": {"term": "host"}}).json()
        assert called["result"]["structuredContent"]["term"] == "Host"

        trace = http.get("/api/trace", params={"since": 0}).json()["records"]
        assert {r["direction"] for r in trace} == {"client->server", "server->client"}

        export = http.get("/api/trace/export")
        assert export.status_code == 200 and export.text.count("\n") == len(trace)

        http.post("/api/disconnect", json={})


def test_ui_rejects_foreign_host_and_non_json(ui_url: str) -> None:
    with httpx2.Client(base_url=ui_url, timeout=10) as http:
        assert http.get("/api/status", headers={"Host": "attacker.example"}).status_code == 400
        assert http.post("/api/server/start", content=b"port=1", headers={"Content-Type": "text/plain"}).status_code == 400


@pytest.mark.parametrize(("host", "expected"), [("127.0.0.1", True), ("localhost", True), ("::1", True), ("0.0.0.0", False), ("10.1.2.3", False)])
def test_is_loopback(host: str, expected: bool) -> None:
    assert is_loopback(host) is expected

