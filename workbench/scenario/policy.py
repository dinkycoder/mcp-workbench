"""Host-side approval policy: auto, human on the loop, human in the loop.

DIA's chief AI officer drew the line by reversibility: some mission areas can
accept "a human on the loop", but irreversible ones such as fires always keep
"a human in the loop". This module turns that into code the *host* owns.

* ``auto``: run without asking (read-only staff work).
* ``human_on_loop``: run, but tell the operator, who can countermand.
* ``human_in_loop``: do not run until a person has decided.

Why the host decides, not the server: MCP tool annotations
(``readOnlyHint``, ``destructiveHint``) are claims made by the server. A host
must not let a server talk its way out of an approval. So the policy below is
written by whoever runs the host; annotations are only a fallback for tools
the policy does not name, and that fallback fails safe.
"""

from __future__ import annotations

from typing import Literal

from mcp.types import ToolAnnotations

Mode = Literal["auto", "human_on_loop", "human_in_loop"]

# Written by the host's operator, not taken from any server.
HOST_POLICY: dict[str, Mode] = {
    "retask_asset": "human_on_loop",
    "nominate_for_engagement": "human_on_loop",
    "decide_engagement": "human_in_loop",
}


def mode_for(tool_name: str, annotations: ToolAnnotations | None = None) -> tuple[Mode, str]:
    """Return the approval mode for a tool and the reason for it."""
    if tool_name in HOST_POLICY:
        return HOST_POLICY[tool_name], "named in the host policy"
    if annotations is not None and annotations.read_only_hint is True:
        return "auto", "not in host policy; server marks it read-only"
    return "human_in_loop", "not in host policy and not marked read-only: fail safe"
