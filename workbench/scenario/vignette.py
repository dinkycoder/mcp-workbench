"""The scripted scenario: the host (operator console) drives the directorates.

The storyline, in order:

1. J2 reads the requirements and assesses H-1 (a Redland forward logistics
   node at NAI-04). J2 asks J6 about feed health: UAS-1's link is degraded by
   cyber event CY-01, so the assessment is "likely" with moderate confidence.
2. J2 finds the collection gaps and recommends moving UAS-2 to NAI-04.
3. The host retasks UAS-2 (human ON the loop: the operator is told and may
   countermand). Fresh imagery arrives.
4. J2 reassesses: "very likely", high confidence.
5. J3 gathers staff estimates: J2's assessment, J4's route sustainment (J4
   asks J2 itself) and J5's plan impact (J5 asks J2 too).
6. J3 nominates the node for engagement, attaching J2's evidence.
7. Human IN the loop: nothing further happens until a person decides. The
   decision, and who made it, goes to J3 and into the trace. Notional only:
   no effects are simulated.

Approvals are enforced by the host (see ``policy.py``), never left to servers.
"""

from __future__ import annotations

import inspect
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp.types import TextContent

from workbench.client import connect
from workbench.scenario import CALLER_KEY, CORRELATION_KEY, MARKING
from workbench.scenario.agents import APPROVAL_KEY
from workbench.scenario.approval import ApprovalKey
from workbench.scenario.policy import mode_for
from workbench.trace import TraceRecorder

# A decider shows a nomination to a person and returns (decision, approver),
# or None when no person is available, in which case nothing happens. It may be
# async (the web UI waits for a click) or plain (the command line uses input()).
Choice = tuple[str, str] | None
Decider = Callable[[dict[str, Any]], Choice | Awaitable[Choice]]
Say = Callable[[str], None]


class ToolFailed(RuntimeError):
    pass


def describe_failure(exc: BaseException) -> str:
    """One readable line from a (possibly grouped) transport failure."""
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(describe_failure(e) for e in exc.exceptions)
    return f"{type(exc).__name__}: {exc}"


class Host:
    """The operator console: calls directorates and enforces the approval policy."""

    def __init__(self, urls: dict[str, str], trace_dir: Path | None, say: Say, decider: Decider,
                 signer: Any = None, approval_key: ApprovalKey | None = None) -> None:
        self.urls = urls
        self.signer = signer  # slice 4a: signs every call as HOST (None without the gateway)
        # Slice 4b: signs human approvals. J3 holds the public half; without
        # this key the host cannot get any decision accepted (fail safe).
        self.approval_key = approval_key
        self.recorder = TraceRecorder(trace_dir=trace_dir)
        self.correlation_id = f"run-{uuid.uuid4().hex[:8]}"
        self.say = say
        self.decider = decider
        self.approvals: list[dict[str, Any]] = []
        # role -> tool name -> annotations, from each agent's tools/list.
        self._annotations: dict[str, dict[str, Any]] = {}

    async def call(self, role: str, tool: str, arguments: dict[str, Any], extra_meta: dict[str, Any] | None = None) -> dict[str, Any]:
        meta = {CORRELATION_KEY: self.correlation_id, CALLER_KEY: "HOST", **(extra_meta or {})}
        if role not in self._annotations:
            await self.list_tools(role)
        mode, why = mode_for(tool, self._annotations[role].get(tool))
        self._gate(role, tool, arguments, mode, why, extra_meta)
        try:
            async with connect("http", self.recorder, url=self.urls[role], signer=self.signer) as client:
                result = await client.call_tool(tool, arguments, meta=meta)
        except Exception as exc:  # noqa: BLE001 - e.g. refused by the gateway (HTTP 403)
            raise ToolFailed(f"{role}.{tool}: {describe_failure(exc)}") from exc
        if result.is_error or not result.structured_content:
            text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
            raise ToolFailed(f"{role}.{tool}: {text}")
        product = result.structured_content
        assert product["marking"] == MARKING, "every product must carry the synthetic marking"
        return dict(product["data"])

    async def list_tools(self, role: str) -> list[Any]:
        """``tools/list`` on one directorate (also caches its annotations for the gate)."""
        async with connect("http", self.recorder, url=self.urls[role], signer=self.signer) as client:
            listed = await client.list_tools()
        self._annotations[role] = {t.name: t.annotations for t in listed.tools}
        return list(listed.tools)

    def mode_of(self, role: str, tool: str) -> str:
        """The approval mode the host applies to ``role``'s ``tool``."""
        return mode_for(tool, self._annotations.get(role, {}).get(tool))[0]

    def _gate(self, role: str, tool: str, arguments: dict[str, Any], mode: str, why: str, extra_meta: dict[str, Any] | None) -> None:
        """Apply the approval mode before the call goes out."""
        if mode == "human_on_loop":
            self.say(f"   [human ON the loop] {role}.{tool} proceeds; operator notified and may countermand ({why}).")
            self.approvals.append({"tool": tool, "mode": mode, "arguments": arguments, "outcome": "proceeded; operator notified"})
        elif mode == "human_in_loop" and not (extra_meta and APPROVAL_KEY in extra_meta):
            raise ToolFailed(f"{role}.{tool} needs a human decision first ({why}).")


def _assessment_line(a: dict[str, Any]) -> str:
    return f"{a['likelihood']} (p={a['probability']}), {a['confidence']} confidence"


async def run_vignette(host: Host) -> dict[str, Any]:
    """Run the storyline and return a summary of what happened."""
    say = host.say
    summary: dict[str, Any] = {"correlation_id": host.correlation_id, "marking": MARKING}

    say("1. J2: requirements and first all-source assessment of H-1")
    req = await host.call("J2", "list_requirements", {})
    summary["operation"] = req["missions"]["operation"]
    say(f"   Operation {req['missions']['operation']}. PIR-1: {req['pirs'][0]['question']}")
    first = await host.call("J2", "all_source_assessment", {"hypothesis_id": "H-1"})
    a1 = first["assessment"]
    summary["assessment_before"] = {k: a1[k] for k in ("likelihood", "probability", "confidence")}
    say(f"   H-1: {first['statement']} -> {_assessment_line(a1)}")
    for d in a1["drivers"]:
        say(f"     - {d}")

    say("2. J2: collection gaps for PIR-1")
    gaps = await host.call("J2", "assess_collection_gaps", {"pir_id": "PIR-1"})
    for nai in gaps["by_nai"]:
        degraded = ", ".join(f"{b['asset']} ({b['link']} {b['status']}, {b['cause']})" for b in nai["degraded_assets"]) or "none"
        say(f"   {nai['nai']}: gaps {nai['gaps'] or 'none'}; degraded assets: {degraded}")
    rec = next(r for r in gaps["recommendations"] if r["to_nai"] == "NAI-04")
    say(f"   Recommendation: move {rec['asset']} from {rec['currently_on']} to {rec['to_nai']} ({rec['why']})")

    say("3. Retask the asset")
    order = await host.call("J2", "retask_asset", {"asset_id": rec["asset"], "nai_id": "NAI-04", "reason": rec["why"]})
    new = order["new_report"]
    summary["new_report"] = new["id"]
    say(f"   {new['id']} ({new['discipline']} {new['reliability']}{new['credibility']}): {new['summary']}")

    say("4. J2: reassess H-1")
    second = await host.call("J2", "all_source_assessment", {"hypothesis_id": "H-1"})
    a2 = second["assessment"]
    summary["assessment_after"] = {k: a2[k] for k in ("likelihood", "probability", "confidence")}
    say(f"   H-1 -> {_assessment_line(a2)}")

    say("5. J3: staff estimates for NAI-04 (J3 asks J2, J4 and J5; J4 and J5 ask J2)")
    est = await host.call("J3", "request_staff_estimates", {"nai_id": "NAI-04"})
    for j4 in est["J4"]:
        say(f"   J4 {j4['route']}: convoy risk {j4['convoy_risk']}. {j4['recommendation'] or ''}".rstrip())
    for dp in est["J5"]["decision_points"]:
        say(f"   J5 {dp['id']}: condition met={dp['condition_met']}. {dp['consequence']}")

    say("6. J3: nominate for engagement")
    nom = await host.call("J3", "nominate_for_engagement", {
        "nai_id": "NAI-04",
        "rationale": "Forward logistics node assessed very likely with high confidence; DP-2 met; supports Branch Plan B2.",
    })
    summary["nomination"] = nom["id"]
    say(f"   {nom['id']} status {nom['status']}")

    say("7. Human IN the loop")
    await human_decision(host, nom, summary)
    return summary


async def human_decision(host: Host, nom: dict[str, Any], summary: dict[str, Any]) -> None:
    """Step 7, shared by the scripted and model-driven runs: only a person decides."""
    say = host.say
    choice = host.decider(nom)
    if inspect.isawaitable(choice):
        choice = await choice
    if choice is None:
        say("   No human decision available. Nomination stays PENDING; nothing happens (fail safe).")
        summary["decision"] = None
        host.approvals.append({"tool": "decide_engagement", "mode": "human_in_loop", "outcome": "no decision; not called"})
        return
    decision, approver = choice
    # Slice 4b: sign what the person decided AND a hash of the evidence they
    # were shown, so J3 can tell if anything changed on the way.
    if host.approval_key is not None:
        record = host.approval_key.sign(nomination_id=nom["id"], decision=decision, approver=approver,
                                        evidence=nom["evidence"])
        say(f"   Approval signed with the operator console's key {record['key_fingerprint']}.")
    else:
        record = {"approver": approver, "decision": decision, "nomination_id": nom["id"],
                  "decided_at": datetime.now(UTC).isoformat(timespec="seconds")}
        say("   No approval key: the record is unsigned, so J3 will refuse it.")
    host.approvals.append({"tool": "decide_engagement", "mode": "human_in_loop",
                           **{k: v for k, v in record.items() if k != "signature"}})
    result = await host.call("J3", "decide_engagement",
                             {"nomination_id": nom["id"], "decision": decision, "approver": approver},
                             extra_meta={APPROVAL_KEY: record})
    summary["decision"] = {"status": result["status"], "decided_by": result["decided_by"],
                           "approval": result.get("approval")}
    say(f"   {result['id']} {result['status']} by {result['decided_by']}; J3 verified the signature. "
        f"Effects: {result['effects']}")


def describe_nomination(nom: dict[str, Any]) -> str:
    """The text a human sees before deciding: evidence, not just a conclusion."""
    ev = nom["evidence"]
    lines = [
        f"   NOMINATION {nom['id']} at {nom['nai']} ({MARKING})",
        f"   Rationale: {nom['rationale']}",
        f"   J2 assessment: {ev['likelihood']} (p={ev['probability']}), {ev['confidence']} confidence",
        "   Why this confidence:",
        *[f"     - {d}" for d in ev["drivers"]],
        "   What would change it:",
        *[f"     - {w}" for w in ev["would_change"]],
        "   Evidence counted (rating, age, weight):",
        *[f"     - {r['id']} {r['discipline']} {r['rating']}, {r['age_hours']} h, {r['weight']}" for r in ev["reports"]],
    ]
    if ev["set_aside"]:
        lines.append("   Set aside:")
        lines += [f"     - {s['report_id']}: {s['reason']}" for s in ev["set_aside"]]
    return "\n".join(lines)
