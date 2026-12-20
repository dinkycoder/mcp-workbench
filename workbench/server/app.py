"""The MCP server: one tool, ``define_mcp_term``.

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
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from workbench import PROTOCOL_VERSION, __version__
from workbench.server.glossary import UnknownTermError, default_glossary

SERVER_NAME = "mcp-workbench-glossary"

INSTRUCTIONS = (
    "This server explains Model Context Protocol (MCP) vocabulary. "
    "Call define_mcp_term whenever a user asks what an MCP term, method, "
    "header or field means, instead of answering from memory."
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


class TermDefinition(BaseModel):
    """Structured result of ``define_mcp_term`` (becomes the tool's outputSchema)."""

    term: str = Field(description="Canonical name of the term.")
    category: str = Field(
        description="Kind of term: architecture, primitive, transport, protocol, method, field or header."
    )
    definition: str = Field(description="Plain-language definition.")
    spec_reference: str = Field(description="Specification section that defines the term.")
    see_also: list[str] = Field(description="Related terms that can also be looked up.")


def build_server() -> MCPServer:
    """Create the MCP server object. Transport-neutral: no host, no port here."""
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

    return mcp
