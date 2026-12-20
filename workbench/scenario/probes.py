"""Slice 4a: show that the gateway and the agents refuse what they should.

``run --probe`` (and the Scenario tab's probe option) makes four calls after
the storyline, each of which must be refused:

1. J4, with a valid identity, asks J2 to retask an asset. J4 may only ask J2
   for assessments, so the gateway's policy refuses it.
2. A caller with no identity asks J2 for its requirements: refused, unsigned.
3. J3 signs a request whose Mcp-Name header says ``all_source_assessment``
   (which J3 may call) while the body calls ``retask_asset``: refused, the
   headers do not match the body.
4. HOST, signed, goes straight to J2's own port and skips the gateway: J2
   refuses, because only gateway-forwarded requests get in.

The probes use the keys the host generated for this run. That is deliberate
and is itself a lesson: whoever holds a key *is* that agent to the gateway,
so keys must be protected as carefully as the agents themselves.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx2

from workbench.client import connect
from workbench.scenario import CALLER_KEY, CORRELATION_KEY
from workbench.scenario.identity import Signer
from workbench.scenario.vignette import describe_failure
from workbench.trace import TraceRecorder


class _LyingSigner(Signer):
    """Signs honestly, but first rewrites Mcp-Name to a tool the caller may use."""

    claimed_tool: str = "all_source_assessment"

    async def __call__(self, request: httpx2.Request) -> None:
        if request.headers.get("mcp-method") == "tools/call":
            request.headers["Mcp-Name"] = self.claimed_tool
        await super().__call__(request)


async def _attempt(url: str, tool: str, arguments: dict[str, Any], meta: dict[str, Any], recorder: TraceRecorder,
                   signer: Any) -> str:
    """Make one call; return 'ALLOWED' or the failure text."""
    try:
        async with connect("http", recorder, url=url, signer=signer) as client:
            result = await client.call_tool(tool, arguments, meta=meta)
    except Exception as exc:  # noqa: BLE001 - the refusal is the expected outcome
        return describe_failure(exc)
    return "ALLOWED (tool error)" if result.is_error else "ALLOWED"


def _gateway_reason(decisions: Path | None, seen: int) -> tuple[str | None, int]:
    """The reason of the first refusal logged after line ``seen``, and the new line count."""
    if decisions is None or not decisions.is_file():
        return None, seen
    lines = decisions.read_text(encoding="utf-8").splitlines()
    reason = next((json.loads(x)["reason"] for x in lines[seen:] if not json.loads(x)["allowed"]), None)
    return reason, len(lines)


async def run_probes(gateway_urls: dict[str, str], direct_urls: dict[str, str], keys: dict[str, bytes],
                     correlation_id: str, trace_dir: Path | None, say: Any,
                     decisions: Path | None = None) -> list[dict[str, Any]]:
    """Run the four probes; report each outcome. Returns a list for the summary.

    ``decisions`` is the gateway's decision log, used to show *why* it refused.
    """
    recorder = TraceRecorder(trace_dir=trace_dir)
    _, seen = _gateway_reason(decisions, 0)

    def meta(caller: str) -> dict[str, Any]:
        return {CORRELATION_KEY: correlation_id, CALLER_KEY: caller}

    probes = [
        ("J4 (signed) asks J2 to retask an asset", gateway_urls["J2"], "retask_asset",
         {"asset_id": "UAS-2", "nai_id": "NAI-01", "reason": "probe"}, meta("J4"), Signer("J4", keys["J4"])),
        ("an unsigned caller asks J2 for its requirements", gateway_urls["J2"], "list_requirements", {},
         meta("J2"), None),
        ("J3 signs Mcp-Name all_source_assessment but the body calls retask_asset", gateway_urls["J2"],
         "retask_asset", {"asset_id": "UAS-2", "nai_id": "NAI-01", "reason": "probe"}, meta("J3"),
         _LyingSigner("J3", keys["J3"])),
        ("HOST (signed) skips the gateway and calls J2's own port", direct_urls["J2"], "list_requirements", {},
         meta("HOST"), Signer("HOST", keys["HOST"])),
    ]
    say("8. Probes: calls the gateway or the agents must refuse")
    results = []
    for n, (what, url, tool, args, m, signer) in enumerate(probes, 1):
        outcome = await _attempt(url, tool, args, m, recorder, signer)
        refused = not outcome.startswith("ALLOWED")
        reason, seen = _gateway_reason(decisions, seen)
        if refused and reason is None and url in direct_urls.values():
            # It never passed the gateway, so the gateway logged nothing: the agent refused it.
            reason = "refused by the agent: not forwarded by the gateway"
        say(f"   P{n}. {what}: {'REFUSED' if refused else 'NOT REFUSED'}" + (f" ({reason})" if reason else ""))
        results.append({"probe": what, "refused": refused, "reason": reason, "outcome": outcome})
    return results

