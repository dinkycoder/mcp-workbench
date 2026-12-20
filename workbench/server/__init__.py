"""MCP server side of the workbench: a glossary tool (define_mcp_term) and a
transport-lifecycle tool (server_status)."""

from workbench.server.app import build_server

__all__ = ["build_server"]
