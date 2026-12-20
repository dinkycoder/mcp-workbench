"""The MCP server: two tools, ``define_mcp_term`` and ``server_status``.

MCP concepts demonstrated here
------------------------------
* ``MCPServer`` (v2's name for v1's ``FastMCP``) is the high-level server.
  You describe *what* the server is; ``run()`` decides *how* it is served.
* ``@mcp.tool()`` turns a typed Python function into an MCP **tool**. The SDK
  derives the tool's ``inputSchema`` from the type hints and its
  ``outputSchema`` from the return type, so we never write JSON Schema or
  JSON-RPC by hand.
* The function's **name and docstring become what the model reads** in
  ``tools/list``. Models choose tools from those words, so they are written
  for an LLM: what it does, when to use it, what comes back.
* Raising ``ToolError`` produces a tool result with ``isError: true`` whose
  text the model can read and act on (for example, retry with a suggestion).
  That is different from a JSON-RPC error, which means the *request* failed.
* ``server_status`` is identical code on every transport, yet its answers differ:
  over stdio each connection gets a fresh process, over HTTP every client shares
  one. See ``workbench/server/status.py``.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from workbench import PROTOCOL_VERSION, __version__
from workbench.server.glossary import UnknownTermError, default_glossary
from workbench.server.status import ProcessStatus

SERVER_NAME = "mcp-workbench-glossary"

INSTRUCTIONS = (
    "This server explains Model Context Protocol (MCP) vocabulary. "
    "Call define_mcp_term whenever a user asks what an MCP term, method, "
    "header or field means, instead of answering from memory. "
    "Call server_status to see which transport this server runs on and how long "
    "its process has lived."
)


# What the model reads in tools/list. Written for an LLM: what the tool does,
# when to choose it, what it returns and how to recover from an error.
TOOL_DESCRIPTION = (
    "Define a Model Context Protocol (MCP) term in plain language. "
    "Use this when the user asks what an MCP concept, JSON-RPC method, HTTP header "
    "or message field means, for example 'what is tools/call?', 'explain the Mcp-Name "
    "header' or 'what does _meta carry?'. Definitions follow MCP specification "
    "revision 2026-07-28. Returns the canonical term, its category, a definition, the "
    "spec section and related terms. If the term is unknown, the error lists the "
    "closest known terms: retry with one of those."
)


STATUS_DESCRIPTION = (
    "Report facts about this MCP server's own process: the transport it is served "
    "over (stdio or http), its process ID, when it started, its uptime and how many "
    "tool calls it has served, plus a sentence explaining that transport's "
    "lifecycle. Use this when the user asks how stdio and Streamable HTTP differ, "
    "whether the server was restarted, or whether several clients share one server. "
    "Takes no arguments. Calling it counts as a tool call."
)


class ServerStatus(BaseModel):
    """Structured result of ``server_status`` (becomes the tool's outputSchema)."""

    transport: str = Field(description="Transport this process serves: stdio, http or in-memory.")
    process_id: int = Field(description="Operating-system process ID of the server.")
    started_at: str = Field(description="When this server process started (ISO 8601, UTC).")
    uptime_seconds: float = Field(description="Seconds since this server process started.")
    tool_calls_served: int = Field(
        description="Tool calls this process has served so far, including this one, from every client."
    )
    lifecycle: str = Field(description="What the transport means for who owns this process and how long it lives.")


class TermDefinition(BaseModel):
    """Structured result of ``define_mcp_term`` (becomes the tool's outputSchema)."""

    term: str = Field(description="Canonical name of the term.")
    category: str = Field(
        description="Kind of term: architecture, primitive, transport, protocol, method, field or header."
    )
    definition: str = Field(description="Plain-language definition.")
    spec_reference: str = Field(description="Specification section that defines the term.")
    see_also: list[str] = Field(description="Related terms that can also be looked up.")


def build_server(transport: str = "in-memory") -> MCPServer:
    """Create the MCP server object.

    The tools are transport-neutral: no host or port here. ``transport`` is only
    a label that ``server_status`` reports; ``python -m workbench.server`` passes
    the value of its ``--transport`` flag.
    """
    mcp = MCPServer(
        SERVER_NAME,
        title="MCP Workbench glossary",
        version=__version__,
        instructions=INSTRUCTIONS,
        # The SDK configures the root logger at this level. Logs go to stderr,
        # which is safe on stdio (stdout is reserved for protocol messages).
        log_level="WARNING",
    )

    glossary = default_glossary()
    # One per process: over HTTP every client shares it, over stdio each
    # connection launches a new process and therefore gets a new one.
    status = ProcessStatus(transport)

    @mcp.tool(
        title="Define an MCP term",
        description=TOOL_DESCRIPTION,
        # Hints for hosts: this tool only reads local data and has no side effects.
        annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False),
    )
    def define_mcp_term(
        term: Annotated[
            str,
            Field(
                description=(
                    "The MCP term to define, as the user wrote it. Case, spaces and "
                    "hyphens are ignored. Examples: 'tools/call', 'Streamable HTTP', "
                    "'_meta', 'Mcp-Name', 'host'."
                ),
                min_length=1,
                max_length=100,
                # JSON Schema "examples": shown to models and used by the UI to pre-fill.
                examples=["tools/call", "Streamable HTTP", "_meta"],
            ),
        ],
    ) -> TermDefinition:
        """Look up ``term`` in the glossary (the model reads TOOL_DESCRIPTION, not this)."""
        status.count_call()
        try:
            entry = glossary.lookup(term)
        except UnknownTermError as exc:
            # ToolError -> CallToolResult(isError=True) with this text as content.
            raise ToolError(str(exc)) from exc
        return TermDefinition(
            term=entry.term,
            category=entry.category,
            definition=entry.definition,
            spec_reference=f"MCP specification {PROTOCOL_VERSION}, {entry.spec_section}",
            see_also=list(entry.see_also),
        )

    @mcp.tool(
        title="Show server process status",
        description=STATUS_DESCRIPTION,
        # Not idempotent: every call raises tool_calls_served. Reads nothing outside the process.
        annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=False, open_world_hint=False),
    )
    def server_status() -> ServerStatus:
        """Report this process's transport, identity and call count."""
        calls = status.count_call()
        return ServerStatus(
            transport=status.transport,
            process_id=status.process_id,
            started_at=status.started_at.isoformat(timespec="seconds"),
            uptime_seconds=status.uptime_seconds,
            tool_calls_served=calls,
            lifecycle=status.lifecycle,
        )

    return mcp
