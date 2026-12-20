"""MCP Workbench: build, test and *watch* Model Context Protocol traffic.

The package is split the same way MCP itself is split:

* ``workbench.server`` - an MCP **server** exposing two tools.
* ``workbench.client`` - an MCP **client** that connects over stdio or HTTP.
* ``workbench.trace``  - a wiretap that records every JSON-RPC message.
* ``workbench.ui``     - a small web **host** that drives the client.
"""

__version__ = "0.1.0"

#: The MCP specification revision this build targets. Every modern (2026-era)
#: request carries this value, both in ``_meta`` and, over HTTP, in the
#: ``MCP-Protocol-Version`` header.
PROTOCOL_VERSION = "2026-07-28"

#: Default network locations. Loopback only, so nothing is exposed to the LAN
#: unless you explicitly ask for it.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_SERVER_PORT = 8765
DEFAULT_UI_PORT = 8700
DEFAULT_MCP_PATH = "/mcp"
