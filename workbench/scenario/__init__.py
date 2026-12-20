"""Synthetic combatant-command scenario: directorate agents talking over MCP.

This package imagines the day DIA's chief AI officer described in August 2026:
a collection-management agent (J2) talking to operations and fires (J3),
contested logistics (J4), plans (J5) and C4/cyber (J6) agents.

Everything here is **synthetic**: a fictional theater (Blueland, Redland,
Grayland), fictional units, a fictional map grid and generated mission names
prefixed ``EX``. Every record and every tool result carries ``MARKING``. No
real places, units, adversaries, systems or frequencies appear anywhere.

Each directorate is its own MCP server (one process, one port) and also an MCP
client of the directorates it needs, so agent-to-agent traffic is ordinary MCP
``tools/call`` over Streamable HTTP. A correlation ID in ``_meta`` ties every
hop of one scenario run together in the trace.
"""

from __future__ import annotations

MARKING = "SYNTHETIC // UNCLASSIFIED // EXERCISE ONLY"

# Directorates in this slice, with their default local ports (8800 + number).
ROLES: dict[str, str] = {
    "J2": "Intelligence: collection management and all-source fusion",
    "J3": "Operations and fires",
    "J4": "Contested logistics",
    "J5": "Plans",
    "J6": "C4 and cyber",
}
DEFAULT_PORTS: dict[str, int] = {"J2": 8802, "J3": 8803, "J4": 8804, "J5": 8805, "J6": 8806}

# Custom _meta keys must not use the reserved io.modelcontextprotocol/ prefix;
# a reverse-DNS prefix of our own keeps them from clashing with anyone else's.
META_PREFIX = "io.github.mcp-workbench/"
CORRELATION_KEY = META_PREFIX + "correlationId"
CALLER_KEY = META_PREFIX + "callerAgent"

DEFAULT_SEED = 7
DEFAULT_GATEWAY_PORT = 8800  # slice 4a: the policy gateway in front of J2-J6
