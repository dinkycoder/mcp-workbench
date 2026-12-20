"""The directorate agents: J2, J3, J4, J5 and J6 as MCP servers.

Agent-to-agent over MCP
-----------------------
Each directorate runs as its own MCP server (its own process and port). When
an agent needs another directorate, it becomes an MCP *client* of that agent
and calls its tools with ordinary ``tools/call`` over Streamable HTTP. So
"agents talking to agents" needs no new protocol here: an agent is a server
to its callers and a client to its peers.

Why HTTP: several agents call J2 (J3, J4 and J5 all ask it for assessments).
Over stdio each caller would launch its own private J2 with its own memory, so
J2's retasking would be invisible to the others. Over HTTP they all reach the
same J2 process (see ``server_status`` in the glossary server).

Correlation: the caller puts a correlation ID and its own name in ``_meta``
(keys under ``io.github.mcp-workbench/``). Each agent copies the ID onto every
call it makes, so the trace files of all five agents can be joined into one
chain of hops.

Each agent's own reasoning is plain Python, so every answer is reproducible.
In slice 3 a model can choose which of these tools the host calls
(``driver.py``); the tools themselves, and what they return, do not change.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations

from workbench import __version__
from workbench.client import connect
from workbench.scenario import CALLER_KEY, CORRELATION_KEY, MARKING, META_PREFIX, ROLES
from workbench.scenario.approval import verify_approval
from workbench.scenario.fusion import FRESH_HOURS, age_hours, confidence_at_least, fuse
from workbench.scenario.world import SCENARIO_NOW
from workbench.trace import TraceRecorder

APPROVAL_KEY = META_PREFIX + "humanApproval"

READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)
CHANGES_STATE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
IRREVERSIBLE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)

# Assets that can be moved to a new NAI (imagery passes, HUMINT and OSINT cannot).
TASKABLE_ASSETS = {"UAS-1", "UAS-2", "SIG-TEAM-1", "GSN-ARRAY-1"}

NaiId = Annotated[str, Field(pattern=r"^NAI-\d{2}$", description="Named area of interest, e.g. 'NAI-04'.", examples=["NAI-04"])]
HypothesisId = Annotated[str, Field(pattern=r"^H-\d+$", description="Hypothesis ID, e.g. 'H-1'.", examples=["H-1"])]


class StaffProduct(BaseModel):
    """Every tool result: a marked staff product (this becomes the outputSchema)."""

    marking: str = Field(description="Classification-style marking. Always synthetic.")
    agent: str = Field(description="Directorate that produced this product.")
    product: str = Field(description="What this product is.")
    correlation_id: str | None = Field(description="Scenario run this product belongs to, from _meta.")
    data: dict[str, Any] = Field(description="The product's content.")


def correlation_of(ctx: Context) -> str | None:
    meta = ctx.request_context.meta or {}
    value = meta.get(CORRELATION_KEY)
    return str(value) if value is not None else None


class Peers:
    """This agent's MCP connections to the other directorates."""

    def __init__(self, role: str, urls: dict[str, str], recorder: TraceRecorder, signer: Any = None) -> None:
        self.role = role
        self.urls = urls
        self.recorder = recorder
        self.signer = signer  # slice 4a: signs each call as this agent (None without the gateway)

    async def call(self, ctx: Context, peer: str, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call ``peer``'s ``tool`` and return its product's ``data``."""
        url = self.urls.get(peer)
        if url is None:
            raise ToolError(f"{self.role} has no connection configured for {peer}.")
        meta = {CORRELATION_KEY: correlation_of(ctx) or "uncorrelated", CALLER_KEY: self.role}
        try:
            async with connect("http", self.recorder, url=url, signer=self.signer) as client:
                result = await client.call_tool(tool, arguments or {}, meta=meta)
        except ToolError:
            raise
        except Exception as exc:  # network failure, peer down
            raise ToolError(f"{self.role} could not reach {peer} at {url}: {exc}") from exc
        if result.is_error or not result.structured_content:
            text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
            raise ToolError(f"{peer}.{tool} failed: {text}")
        return dict(result.structured_content["data"])


def _server(role: str) -> MCPServer:
    return MCPServer(
        f"scenario-{role.lower()}",
        title=f"{role} agent ({ROLES[role]})",
        version=__version__,
        instructions=(
            f"You are connected to the {role} agent ({ROLES[role]}) in a synthetic exercise. "
            f"All content is marked {MARKING}. Products are notional and for training only."
        ),
        log_level="WARNING",
    )


def _product(role: str, product: str, ctx: Context, data: dict[str, Any]) -> StaffProduct:
    return StaffProduct(marking=MARKING, agent=role, product=product, correlation_id=correlation_of(ctx), data=data)


# --------------------------------------------------------------------------- J6
def build_j6(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J6")

    @mcp.tool(title="List communications links", annotations=READ_ONLY,
              description="List every communications link J6 manages, with status (NOMINAL, DEGRADED, OFFLINE), cause and latency. Collection feeds depend on these links.")
    async def list_links(ctx: Context) -> StaffProduct:
        return _product("J6", "link status board", ctx, {"links": world["links"]})

    @mcp.tool(title="Get one link's status", annotations=READ_ONLY,
              description="Status of one communications link, e.g. 'L-UAS-1', including any open cyber event affecting it.")
    async def get_link_status(link_id: Annotated[str, Field(pattern=r"^L-[A-Z0-9-]+$", examples=["L-UAS-1"])], ctx: Context) -> StaffProduct:
        link = world["links"].get(link_id)
        if link is None:
            raise ToolError(f"Unknown link '{link_id}'. Known links: {', '.join(world['links'])}.")
        events = [e for e in world["cyber_events"] if link_id in e["affects"]]
        return _product("J6", "link status", ctx, {"link_id": link_id, **link, "cyber_events": events})

    @mcp.tool(title="List cyber events", annotations=READ_ONLY,
              description="Open and closed cyber events J6 is tracking, with the links they affect.")
    async def list_cyber_events(ctx: Context) -> StaffProduct:
        return _product("J6", "cyber event log", ctx, {"events": world["cyber_events"]})

    return mcp


# --------------------------------------------------------------------------- J2
def build_j2(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J2")
    next_report = {"n": 901}

    async def feed_status(ctx: Context) -> tuple[dict[str, str], dict[str, Any]]:
        links = (await peers.call(ctx, "J6", "list_links"))["links"]
        status = {asset: links.get(a["link"], {}).get("status", "UNKNOWN") for asset, a in world["assets"].items()}
        return status, links

    @mcp.tool(title="List intelligence requirements", annotations=READ_ONLY,
              description="List the priority intelligence requirements (PIRs), their hypotheses and the named areas of interest (NAIs) they cover.")
    async def list_requirements(ctx: Context) -> StaffProduct:
        return _product("J2", "requirements", ctx, {
            "missions": world["missions"], "pirs": world["pirs"], "hypotheses": world["hypotheses"], "nais": world["nais"],
        })

    @mcp.tool(title="Query all-source reports", annotations=READ_ONLY,
              description="Return raw all-source reports (HUMINT, SIGINT, GEOINT, MASINT, OSINT) with their Admiralty ratings, filtered by NAI, discipline or hypothesis. Use all_source_assessment for a fused judgement.")
    async def query_reports(
        ctx: Context,
        nai_id: Annotated[str | None, Field(description="Filter by NAI, e.g. 'NAI-04'.")] = None,
        discipline: Annotated[Literal["HUMINT", "SIGINT", "GEOINT", "MASINT", "OSINT"] | None, Field(description="Filter by discipline.")] = None,
        hypothesis_id: Annotated[str | None, Field(description="Filter by hypothesis, e.g. 'H-1'.")] = None,
    ) -> StaffProduct:
        reports = [
            r for r in world["reports"]
            if (nai_id is None or r["nai"] == nai_id)
            and (discipline is None or r["discipline"] == discipline)
            and (hypothesis_id is None or r["hypothesis"] == hypothesis_id)
        ]
        return _product("J2", "report extract", ctx, {"count": len(reports), "reports": reports})

    @mcp.tool(title="Report feed quality", annotations=READ_ONLY,
              description="Data-quality profile of every collection feed: link status from J6, latency, and discipline-specific quality notes (imagery age, source ratings, OSINT echoes and influence indicators, sensor health).")
    async def get_feed_quality(ctx: Context) -> StaffProduct:
        status, links = await feed_status(ctx)
        feeds = []
        for asset_id, asset in world["assets"].items():
            mine = [r for r in world["reports"] if r["asset"] == asset_id]
            notes: list[str] = []
            if asset["discipline"] == "GEOINT" and mine:
                newest = min(age_hours(r["observed_at"], SCENARIO_NOW) for r in mine)
                notes.append(f"newest imagery {newest} h old")
            if asset["discipline"] == "HUMINT":
                ratings = sorted({r["reliability"] + r["credibility"] for r in mine})
                second = sum(1 for r in mine if r["second_hand"])
                notes.append(f"source ratings {', '.join(ratings)}; {second} second-hand report(s)")
            if asset["discipline"] == "OSINT":
                origins = {r["origin_id"] for r in mine}
                flagged = sum(1 for r in mine if r["influence_indicators"])
                notes.append(f"{len(mine)} items from {len(origins)} original stories; {flagged} flagged as possible influence")
            link = links.get(asset["link"], {})
            if link.get("status") != "NOMINAL":
                notes.append(f"link {asset['link']} {link.get('status')} ({link.get('cause')}); expect gaps and delay")
            feeds.append({
                "asset": asset_id, "discipline": asset["discipline"], "kind": asset["kind"],
                "assigned_nai": asset["assigned_nai"], "link": asset["link"], "status": status[asset_id],
                "latency_minutes": link.get("latency_minutes"), "reports_held": len(mine), "quality_notes": notes,
            })
        return _product("J2", "feed quality", ctx, {"feeds": feeds})

    @mcp.tool(title="Assess collection gaps", annotations=READ_ONLY,
              description="For one PIR, show which disciplines have fresh coverage of each NAI, where the gaps are, and which healthy assets could fill them. Checks link health with J6.")
    async def assess_collection_gaps(pir_id: Annotated[str, Field(pattern=r"^PIR-\d+$", examples=["PIR-1"])], ctx: Context) -> StaffProduct:
        pir = next((p for p in world["pirs"] if p["id"] == pir_id), None)
        if pir is None:
            raise ToolError(f"Unknown PIR '{pir_id}'. Known: {', '.join(p['id'] for p in world['pirs'])}.")
        status, links = await feed_status(ctx)
        by_nai = []
        recommendations = []
        for nai in pir["nais"]:
            coverage = {}
            for disc in ("GEOINT", "SIGINT", "MASINT", "HUMINT", "OSINT"):
                ages = [age_hours(r["observed_at"], SCENARIO_NOW) for r in world["reports"] if r["nai"] == nai and r["discipline"] == disc]
                coverage[disc] = min(ages) if ages else None
            gaps = [d for d in ("GEOINT", "SIGINT", "MASINT") if coverage[d] is None or coverage[d] > FRESH_HOURS]
            blocked = [
                {"asset": a, "link": world["assets"][a]["link"], "status": status[a], "cause": links[world["assets"][a]["link"]].get("cause")}
                for a in world["assets"] if world["assets"][a]["assigned_nai"] == nai and status[a] != "NOMINAL"
            ]
            for disc in gaps:
                candidates = [
                    a for a in TASKABLE_ASSETS
                    if world["assets"][a]["discipline"] == disc and status[a] == "NOMINAL" and world["assets"][a]["assigned_nai"] != nai
                ]
                for a in sorted(candidates):
                    recommendations.append({
                        "asset": a, "to_nai": nai, "discipline": disc,
                        "currently_on": world["assets"][a]["assigned_nai"],
                        "why": f"{disc} coverage of {nai} is " + ("missing" if coverage[disc] is None else f"{coverage[disc]} h old")
                        + (f"; assigned asset(s) {', '.join(b['asset'] for b in blocked)} degraded" if blocked else ""),
                    })
            by_nai.append({"nai": nai, "freshest_report_age_hours": coverage, "gaps": gaps, "degraded_assets": blocked})
        return _product("J2", "collection gap analysis", ctx, {"pir": pir, "by_nai": by_nai, "recommendations": recommendations})

    @mcp.tool(title="Retask a collection asset", annotations=CHANGES_STATE,
              description="Move a collection asset to a new NAI and return what it collects there. Changes the collection plan, so the host may notify a human operator (human on the loop). Fails if the asset's link is not NOMINAL according to J6.")
    async def retask_asset(
        asset_id: Annotated[str, Field(description="Asset to move, e.g. 'UAS-2'.", examples=["UAS-2"])],
        nai_id: NaiId,
        reason: Annotated[str, Field(min_length=3, max_length=300, description="Why the asset is being moved.")],
        ctx: Context,
    ) -> StaffProduct:
        if asset_id not in TASKABLE_ASSETS:
            raise ToolError(f"'{asset_id}' cannot be retasked. Taskable assets: {', '.join(sorted(TASKABLE_ASSETS))}.")
        if nai_id not in world["nais"]:
            raise ToolError(f"Unknown NAI '{nai_id}'.")
        asset = world["assets"][asset_id]
        link = await peers.call(ctx, "J6", "get_link_status", {"link_id": asset["link"]})
        if link["status"] != "NOMINAL":
            raise ToolError(f"{asset_id} cannot be retasked: J6 reports link {asset['link']} {link['status']} ({link.get('cause')}).")
        previous = asset["assigned_nai"]
        asset["assigned_nai"] = nai_id
        latent = world["latent_observations"].get(f"{asset['discipline']}:{nai_id}")
        report_id = f"R-{next_report['n']}"
        next_report["n"] += 1
        observed = SCENARIO_NOW.isoformat(timespec="minutes")
        report = {
            "id": report_id, "discipline": asset["discipline"], "asset": asset_id, "nai": nai_id,
            "hypothesis": latent["hypothesis"] if latent else None,
            "stance": latent["stance"] if latent else "neutral",
            "reliability": latent["reliability"] if latent else "B", "credibility": latent["credibility"] if latent else "2",
            "observed_at": observed, "reported_at": observed, "second_hand": False, "origin_id": report_id,
            "influence_indicators": [], "quality_notes": [], "marking": MARKING,
            "summary": latent["summary"] if latent else f"No significant activity observed at {nai_id}.",
        }
        world["reports"].append(report)
        return _product("J2", "retasking order and first report", ctx, {
            "asset": asset_id, "from_nai": previous, "to_nai": nai_id, "reason": reason, "new_report": report,
        })

    @mcp.tool(title="All-source assessment", annotations=READ_ONLY,
              description="Fuse every report bearing on a hypothesis into a likelihood (ICD 203 words) and an analytic confidence (low, moderate, high), with the drivers of that confidence, what would change it, per-report weights, echoes counted once and suspected influence items set aside. Checks feed health with J6.")
    async def all_source_assessment(hypothesis_id: HypothesisId, ctx: Context) -> StaffProduct:
        hyp = world["hypotheses"].get(hypothesis_id)
        if hyp is None:
            raise ToolError(f"Unknown hypothesis '{hypothesis_id}'. Known: {', '.join(world['hypotheses'])}.")
        status, _ = await feed_status(ctx)
        reports = [r for r in world["reports"] if r["hypothesis"] == hypothesis_id]
        assessment = fuse(reports, status, SCENARIO_NOW)
        return _product("J2", "all-source assessment", ctx, {
            "hypothesis_id": hypothesis_id, **hyp, "as_of": world["scenario_time"], "assessment": assessment,
        })

    return mcp


# --------------------------------------------------------------------------- J4
def build_j4(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J4")
    log = world["logistics"]

    @mcp.tool(title="List supply points", annotations=READ_ONLY,
              description="Supply points with fuel and ammunition days of supply.")
    async def list_supply_points(ctx: Context) -> StaffProduct:
        return _product("J4", "supply status", ctx, {"supply_points": log["supply_points"], "routes": log["routes"]})

    @mcp.tool(title="Check route sustainment", annotations=READ_ONLY,
              description="Assess whether a main supply route can sustain the force under threat: asks J2 for threat assessments near the route, then reports convoy risk, days of supply and an alternative if the route is contested.")
    async def check_route_sustainment(route_id: Annotated[str, Field(pattern=r"^BLUE-\d$", examples=["BLUE-2"])], ctx: Context) -> StaffProduct:
        route = log["routes"].get(route_id)
        if route is None:
            raise ToolError(f"Unknown route '{route_id}'. Known: {', '.join(log['routes'])}.")
        threats = []
        for hyp_id, hyp in world["hypotheses"].items():
            if hyp["nai"] in route["near_nais"]:
                a = (await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hyp_id}))["assessment"]
                threats.append({"hypothesis": hyp_id, "likelihood": a["likelihood"], "probability": a["probability"], "confidence": a["confidence"]})
        contested = any(t["probability"] >= 0.55 and confidence_at_least(t["confidence"], "moderate") for t in threats)
        risk = "HIGH" if contested else ("ELEVATED" if any(t["probability"] >= 0.45 for t in threats) else "LOW")
        dest = log["supply_points"][route["to"]]
        data: dict[str, Any] = {
            "route": route_id, **route, "convoy_risk": risk, "threats": threats,
            "destination_fuel_days_of_supply": dest["fuel_days_of_supply"],
        }
        if risk != "LOW":
            alts = [(rid, r) for rid, r in log["routes"].items() if rid != route_id and r["to"] == route["to"]]
            if alts:
                alt_id, alt = alts[0]
                extra = alt["transit_hours"] - route["transit_hours"]
                after = round(dest["fuel_days_of_supply"] - log["daily_fuel_consumption_days"] * extra / 24, 2)
                data["recommendation"] = (
                    f"Shift convoys to {alt_id}: +{extra} h transit; {route['to']} fuel falls to {after} days of supply before the first convoy arrives."
                )
        return _product("J4", "route sustainment estimate", ctx, data)

    return mcp


# --------------------------------------------------------------------------- J5
def build_j5(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J5")
    plan = world["plan"]

    @mcp.tool(title="Get the plan", annotations=READ_ONLY,
              description="The operation plan: phases, current phase and decision points with their conditions.")
    async def get_plan(ctx: Context) -> StaffProduct:
        return _product("J5", "plan summary", ctx, plan)

    @mcp.tool(title="Assess plan impact", annotations=READ_ONLY,
              description="Ask J2 for the current assessment of a hypothesis and report which decision points it triggers and what the plan says to do. The decision itself belongs to the commander.")
    async def assess_plan_impact(hypothesis_id: HypothesisId, ctx: Context) -> StaffProduct:
        a = (await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hypothesis_id}))["assessment"]
        points = []
        for dp in plan["decision_points"]:
            cond = dp["condition"]
            if cond["hypothesis"] != hypothesis_id:
                continue
            met = a["probability"] >= cond["min_likelihood"] and confidence_at_least(a["confidence"], cond["min_confidence"])
            points.append({"id": dp["id"], "condition_met": met, "consequence": dp["if_met"] if met else dp["if_not_met"]})
        return _product("J5", "plan impact assessment", ctx, {
            "operation": plan["operation"], "current_phase": plan["current_phase"], "hypothesis_id": hypothesis_id,
            "likelihood": a["likelihood"], "confidence": a["confidence"], "decision_points": points,
            "note": "Decision points inform the commander; they do not decide.",
        })

    return mcp


# --------------------------------------------------------------------------- J3
def build_j3(world: dict[str, Any], peers: Peers, approval_public_key: str | None = None) -> MCPServer:
    """J3. ``approval_public_key`` (slice 4b) verifies the host's signed human approvals."""
    mcp = _server("J3")
    nominations: dict[str, dict[str, Any]] = {}

    def hypothesis_for(nai_id: str) -> str:
        for hyp_id, hyp in world["hypotheses"].items():
            if hyp["nai"] == nai_id:
                return hyp_id
        raise ToolError(f"No hypothesis covers {nai_id}.")

    @mcp.tool(title="Get the operational picture", annotations=READ_ONLY,
              description="Current operation, phase, friendly forces (notional) and named areas of interest.")
    async def get_operational_picture(ctx: Context) -> StaffProduct:
        return _product("J3", "operational picture", ctx, {
            "operation": world["missions"]["operation"], "phase": world["plan"]["current_phase"],
            "friendly_forces": world["friendly_forces"], "nais": world["nais"],
        })

    @mcp.tool(title="Request staff estimates", annotations=READ_ONLY,
              description="For one NAI, gather the staff: J2's all-source assessment, J4's sustainment estimate for routes near it, and J5's plan impact. Returns one combined estimate.")
    async def request_staff_estimates(nai_id: NaiId, ctx: Context) -> StaffProduct:
        hyp_id = hypothesis_for(nai_id)
        j2 = await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hyp_id})
        routes = [rid for rid, r in world["logistics"]["routes"].items() if nai_id in r["near_nais"]]
        j4 = [await peers.call(ctx, "J4", "check_route_sustainment", {"route_id": rid}) for rid in routes]
        j5 = await peers.call(ctx, "J5", "assess_plan_impact", {"hypothesis_id": hyp_id})
        a = j2["assessment"]
        return _product("J3", "combined staff estimate", ctx, {
            "nai": nai_id, "hypothesis": j2["statement"],
            "J2": {"likelihood": a["likelihood"], "probability": a["probability"], "confidence": a["confidence"], "drivers": a["drivers"]},
            "J4": [{"route": e["route"], "convoy_risk": e["convoy_risk"], "recommendation": e.get("recommendation")} for e in j4],
            "J5": {"decision_points": j5["decision_points"]},
        })

    @mcp.tool(title="Nominate for engagement", annotations=CHANGES_STATE,
              description="Nominate the activity at an NAI for engagement, attaching J2's current evidence and confidence. Only creates a nomination: nothing happens until a human decides with decide_engagement. Refused unless J2 assesses the hypothesis at least 'likely' with at least moderate confidence.")
    async def nominate_for_engagement(
        nai_id: NaiId,
        rationale: Annotated[str, Field(min_length=3, max_length=500, description="Why this nomination is proposed.")],
        ctx: Context,
    ) -> StaffProduct:
        hyp_id = hypothesis_for(nai_id)
        j2 = await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hyp_id})
        a = j2["assessment"]
        if not (a["probability"] >= 0.55 and confidence_at_least(a["confidence"], "moderate")):
            raise ToolError(f"Nomination refused: J2 assesses {hyp_id} as {a['likelihood']} with {a['confidence']} confidence; criteria are at least 'likely' and moderate.")
        nom_id = f"N-{len(nominations) + 1}"
        nominations[nom_id] = {
            "id": nom_id, "nai": nai_id, "hypothesis": hyp_id, "rationale": rationale,
            "status": "PENDING_HUMAN_DECISION",
            "evidence": {
                "likelihood": a["likelihood"], "probability": a["probability"], "confidence": a["confidence"],
                "drivers": a["drivers"], "would_change": a["would_change"],
                "reports": [{"id": e["report_id"], "discipline": e["discipline"], "rating": e["rating"], "age_hours": e["age_hours"], "weight": e["weight"]} for e in a["evidence"]],
                "set_aside": a["set_aside"],
            },
            "nominated_at": (SCENARIO_NOW + timedelta(minutes=5)).isoformat(timespec="minutes"),
        }
        return _product("J3", "engagement nomination", ctx, nominations[nom_id])

    @mcp.tool(title="Record a human engagement decision", annotations=IRREVERSIBLE,
              description="Record a human commander's decision (approve or reject) on a pending nomination. Irreversible: the host must obtain the decision from a person first. The request must carry the human approval record in _meta; the server refuses without it. Notional exercise: no effects are simulated.")
    async def decide_engagement(
        nomination_id: Annotated[str, Field(pattern=r"^N-\d+$", examples=["N-1"])],
        decision: Literal["approve", "reject"],
        approver: Annotated[str, Field(min_length=2, max_length=100, description="Name or role of the human who decided.")],
        ctx: Context,
    ) -> StaffProduct:
        nom = nominations.get(nomination_id)
        if nom is None:
            raise ToolError(f"Unknown nomination '{nomination_id}'.")
        if nom["status"] != "PENDING_HUMAN_DECISION":
            raise ToolError(f"{nomination_id} was already decided: {nom['status']}.")
        # Defence in depth: the host must attach the human approval record it
        # collected, signed with the operator console's Ed25519 key (slice 4b).
        # J3 holds only the public key: it can check an approval, never make one.
        record = (ctx.request_context.meta or {}).get(APPROVAL_KEY)
        why = verify_approval(approval_public_key, record, nomination_id=nomination_id, decision=decision,
                              approver=approver, evidence=nom["evidence"])
        if why:
            raise ToolError(f"Refused: {why}. A person must decide, and the operator console must sign it.")
        nom["status"] = "APPROVED" if decision == "approve" else "REJECTED"
        nom["decided_by"] = approver
        nom["decided_at"] = record["decided_at"]
        # Keep the proof with the decision: the signature and what it covers, never a private key.
        nom["approval"] = {k: record[k] for k in ("algorithm", "key_fingerprint", "signature", "evidence_sha256")}
        nom["approval"]["verified_by"] = "J3"
        return _product("J3", "engagement decision record", ctx, {
            **nom, "effects": "none (notional exercise: the decision is recorded and nothing else happens).",
        })

    return mcp


BUILDERS = {"J2": build_j2, "J3": build_j3, "J4": build_j4, "J5": build_j5, "J6": build_j6}


def build_agent(role: str, world: dict[str, Any], peer_urls: dict[str, str], recorder: TraceRecorder,
                signer: Any = None, approval_public_key: str | None = None) -> MCPServer:
    """Build one directorate's MCP server, wired to its peers."""
    if role not in BUILDERS:
        raise ValueError(f"Unknown role {role!r}; expected one of {', '.join(BUILDERS)}")
    peers = Peers(role, peer_urls, recorder, signer)
    if role == "J3":
        return build_j3(world, peers, approval_public_key)
    return BUILDERS[role](world, peers)
