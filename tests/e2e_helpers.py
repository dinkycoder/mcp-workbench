"""The calls both end-to-end tests make, written once."""

from __future__ import annotations

from mcp import Client
from mcp.types import TextContent

from workbench import PROTOCOL_VERSION


async def exercise_server(client: Client) -> None:
    """Negotiate, list tools, call define_mcp_term (good and bad term)."""
    # server/discover negotiated the 2026-07-28 revision.
    assert client.protocol_version == PROTOCOL_VERSION
    assert client.server_info is not None
    assert client.server_info.name == "mcp-workbench-glossary"

    # tools/list
    listed = await client.list_tools()
    tools = {tool.name: tool for tool in listed.tools}
    assert "define_mcp_term" in tools
    schema = tools["define_mcp_term"].input_schema
    assert schema["type"] == "object"
    assert schema["required"] == ["term"]
    assert tools["define_mcp_term"].description

    # tools/call with a known term
    result = await client.call_tool("define_mcp_term", {"term": "tools/call"})
    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["term"] == "tools/call"
    assert "2026-07-28" in result.structured_content["spec_reference"]

    # tools/call with an unknown term: a tool error the model can read
    bad = await client.call_tool("define_mcp_term", {"term": "tool/cal"})
    assert bad.is_error is True
    text = " ".join(block.text for block in bad.content if isinstance(block, TextContent))
    assert "tools/call" in text
