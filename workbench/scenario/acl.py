"""Slice 4a: who may call which tool. Owned by the host's operator; default deny.

The approval policy (``policy.py``) decides whether a *person* must be
involved. This table decides whether a *caller* may make the call at all, and
it is enforced by the gateway, outside every agent, so a misbehaving or
compromised agent cannot grant itself access. It is the zero-trust idea in
miniature: no caller is trusted for being on the network; every call is
checked against an explicit grant.

Each entry is (caller, target) -> the tools it may call. ``ALL`` means every
tool. Anything not listed is refused. Discovery (``server/discover``,
``tools/list``, ``ping``) and notifications are allowed between pairs that
have at least one grant, because a client must discover a server to call it.
"""

from __future__ import annotations

from typing import Any

from workbench.scenario.agents import APPROVAL_KEY

ALL = "*"

GRANTS: dict[tuple[str, str], set[str]] = {
    # The operator console runs the storyline (approvals are enforced separately).
    ("HOST", "J2"): {ALL},
    ("HOST", "J3"): {ALL},
    ("HOST", "J4"): {ALL},
    ("HOST", "J5"): {ALL},
    ("HOST", "J6"): {ALL},
    # Agent to agent: only what the staff work needs.
    ("J2", "J6"): {"list_links", "get_link_status", "list_cyber_events"},
    ("J3", "J2"): {"all_source_assessment"},
    ("J3", "J4"): {"check_route_sustainment"},
    ("J3", "J5"): {"assess_plan_impact"},
    ("J4", "J2"): {"all_source_assessment"},
    ("J5", "J2"): {"all_source_assessment"},
}

DISCOVERY = {"server/discover", "tools/list", "ping"}


def check(caller: str, target: str, method: str, tool: str | None, meta: dict[str, Any] | None) -> str | None:
    """Return None if allowed, otherwise the reason for refusing."""
    grant = GRANTS.get((caller, target))
    if grant is None:
        return f"policy: {caller} has no grant on {target}"
    if method in DISCOVERY or method.startswith("notifications/"):
        return None
    if method != "tools/call":
        return f"policy: {method} is not allowed from {caller} to {target}"
    if ALL not in grant and tool not in grant:
        return f"policy: {caller} may not call {target}.{tool}"
    # The irreversible step needs a human approval record, whoever calls it.
    if tool == "decide_engagement" and not (meta or {}).get(APPROVAL_KEY):
        return "policy: decide_engagement requires a human approval record"
    return None
