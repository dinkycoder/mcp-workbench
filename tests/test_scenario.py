"""Synthetic directorate scenario: world, fusion, approval policy, agents end to end."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest

from mcp.types import TextContent, ToolAnnotations

from tests.conftest import start_process, stop_process
from workbench.client import connect
from workbench.netutil import find_free_port, find_free_ports
from workbench.scenario import CORRELATION_KEY, MARKING, ROLES
from workbench.scenario.approval import evidence_hash
from workbench.scenario.fusion import fuse, weigh_report
from workbench.scenario.hops import collect_hops
from workbench.scenario.policy import mode_for
from workbench.scenario.vignette import Host, run_vignette
from workbench.scenario.world import SCENARIO_NOW, build_world
from workbench.trace import TraceRecorder


def feed_status(world: dict[str, Any]) -> dict[str, str]:
    return {a: world["links"][v["link"]]["status"] for a, v in world["assets"].items()}


def assess(world: dict[str, Any], hypothesis: str, extra: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    reports = [r for r in world["reports"] if r["hypothesis"] == hypothesis] + (extra or [])
    return fuse(reports, feed_status(world), SCENARIO_NOW)


# --- the synthetic world ------------------------------------------------------
def test_world_is_deterministic_and_marked() -> None:
    a, b = build_world(7), build_world(7)
    assert a == b
    assert build_world(8)["missions"] != a["missions"] or build_world(8)["nais"] != a["nais"]
    assert all(name.startswith("EX ") for name in a["missions"].values())
    assert a["marking"] == MARKING
    assert all(r["marking"] == MARKING for r in a["reports"])


def test_world_is_all_source() -> None:
    world = build_world()
    assert {r["discipline"] for r in world["reports"]} == {"HUMINT", "SIGINT", "GEOINT", "MASINT", "OSINT"}
    for r in world["reports"]:
        assert r["reliability"] in "ABCDEF" and r["credibility"] in "123456"


def test_build_world_returns_independent_copies() -> None:
    world = build_world()
    world["assets"]["UAS-2"]["assigned_nai"] = "NAI-99"
    assert build_world()["assets"]["UAS-2"]["assigned_nai"] == "NAI-02"


# --- fusion and confidence ----------------------------------------------------
def test_initial_assessment_is_likely_with_moderate_confidence() -> None:
    a = assess(build_world(), "H-1")
    assert a["likelihood"] == "likely"
    assert a["confidence"] == "moderate"
    assert a["corroborating_disciplines"] == ["MASINT", "SIGINT"]


def test_echoes_count_once_and_influence_items_are_set_aside() -> None:
    a = assess(build_world(), "H-1")
    counted = {e["report_id"] for e in a["evidence"]}
    assert "R-105" in counted and not {"R-106", "R-107"} & counted
    assert {e["report_id"] for e in a["echoes"]} == {"R-106", "R-107"}
    assert [s["report_id"] for s in a["set_aside"]] == ["R-108"]


def test_quality_factors_lower_weight() -> None:
    world = build_world()
    sigint = next(r for r in world["reports"] if r["id"] == "R-101")
    healthy = weigh_report(sigint, "NOMINAL", SCENARIO_NOW)["weight"]
    degraded = weigh_report(sigint, "DEGRADED", SCENARIO_NOW)["weight"]
    assert degraded == pytest.approx(healthy * 0.6, abs=1e-3)
    humint = next(r for r in world["reports"] if r["id"] == "R-103")
    assert weigh_report(humint, "NOMINAL", SCENARIO_NOW)["factors"]["second_hand"] == 0.7
    stale = next(r for r in world["reports"] if r["id"] == "R-102")
    assert weigh_report(stale, "NOMINAL", SCENARIO_NOW)["factors"]["freshness"] == 0.25


def test_fresh_independent_discipline_raises_confidence() -> None:
    world = build_world()
    latent = world["latent_observations"]["GEOINT:NAI-04"]
    fresh = {**latent, "id": "R-T1", "discipline": "GEOINT", "asset": "UAS-2", "nai": "NAI-04",
             "observed_at": SCENARIO_NOW.isoformat(), "origin_id": "R-T1"}
    a = assess(world, "H-1", [fresh])
    assert (a["likelihood"], a["confidence"]) == ("very likely", "high")


def test_fresh_report_through_degraded_feed_is_not_strong() -> None:
    world = build_world()
    latent = world["latent_observations"]["GEOINT:NAI-04"]
    via_uas1 = {**latent, "id": "R-T2", "discipline": "GEOINT", "asset": "UAS-1", "nai": "NAI-04",
                "observed_at": SCENARIO_NOW.isoformat(), "origin_id": "R-T2"}
    a = assess(world, "H-1", [via_uas1])
    assert "R-T2" not in " ".join(a["drivers"][1:2])
    assert any("DEGRADED feed" in d for d in a["drivers"])


def test_refuted_hypothesis_gets_confidence_from_contradicting_evidence() -> None:
    a = assess(build_world(), "H-2")
    assert a["evidence_favours"] == "contradicts"
    assert a["likelihood"] in ("very unlikely", "unlikely")
    assert a["confidence"] == "moderate"


# --- host approval policy -----------------------------------------------------
def test_policy_is_owned_by_the_host() -> None:
    assert mode_for("decide_engagement")[0] == "human_in_loop"
    # A server cannot talk its way out of an approval by claiming read-only.
    lying = ToolAnnotations(read_only_hint=True)
    assert mode_for("decide_engagement", lying)[0] == "human_in_loop"
    assert mode_for("retask_asset")[0] == "human_on_loop"
    assert mode_for("all_source_assessment", ToolAnnotations(read_only_hint=True))[0] == "auto"
    # Unknown and not read-only: fail safe.
    assert mode_for("some_new_tool", ToolAnnotations(read_only_hint=False))[0] == "human_in_loop"
    assert mode_for("some_new_tool", None)[0] == "human_in_loop"


# --- agents end to end over Streamable HTTP ----------------------------------------
@pytest.mark.anyio
async def test_scenario_end_to_end_with_human_approval(agents: tuple[dict[str, str], Path], approval_key) -> None:  # noqa: ANN001
    urls, run_dir = agents
    shown: list[dict[str, Any]] = []

    def decider(nomination: dict[str, Any]) -> tuple[str, str]:
        shown.append(nomination)
        return "approve", "test operator"

    host = Host(urls, run_dir / "HOST", lambda _line: None, decider, approval_key=approval_key)
    summary = await run_vignette(host)

    assert summary["assessment_before"]["likelihood"] == "likely"
    assert summary["assessment_before"]["confidence"] == "moderate"
    assert summary["assessment_after"]["likelihood"] == "very likely"
    assert summary["assessment_after"]["confidence"] == "high"
    assert summary["decision"]["status"] == "APPROVED"
    assert summary["decision"]["decided_by"] == "test operator"
    # Slice 4b: the decision record keeps the signature J3 verified, and which key made it.
    approval = summary["decision"]["approval"]
    assert approval["verified_by"] == "J3" and approval["key_fingerprint"] == approval_key.fingerprint
    assert approval["evidence_sha256"] == evidence_hash(shown[0]["evidence"])
    # The person saw the evidence, including what was set aside, before deciding.
    assert shown[0]["evidence"]["confidence"] == "high"
    assert shown[0]["evidence"]["set_aside"]
    modes = [a["mode"] for a in host.approvals]
    assert modes == ["human_on_loop", "human_on_loop", "human_in_loop"]

    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    pairs = {(h["from"], h["to"]) for h in hops}
    assert {("HOST", "J2"), ("HOST", "J3"), ("J2", "J6"), ("J3", "J2"), ("J3", "J4"), ("J3", "J5"), ("J4", "J2"), ("J5", "J2")} <= pairs
    assert all(h["mcp_name_header"] == h["tool"] for h in hops)
    assert not any(h["is_error"] for h in hops)


@pytest.mark.anyio
async def test_no_human_means_nothing_happens(agents: tuple[dict[str, str], Path]) -> None:
    urls, run_dir = agents
    host = Host(urls, run_dir / "HOST", lambda _line: None, lambda _nom: None)
    summary = await run_vignette(host)
    assert summary["decision"] is None
    assert host.approvals[-1]["outcome"] == "no decision; not called"

    # Calling the irreversible tool directly, without a human approval record, is refused by J3.
    async with connect("http", TraceRecorder(trace_dir=None), url=urls["J3"]) as client:
        result = await client.call_tool(
            "decide_engagement",
            {"nomination_id": summary["nomination"], "decision": "approve", "approver": "someone"},
            meta={CORRELATION_KEY: "test"},
        )
    assert result.is_error is True
    assert "human approval record" in " ".join(b.text for b in result.content if isinstance(b, TextContent))


@pytest.mark.anyio
async def test_degraded_asset_cannot_be_retasked(agents: tuple[dict[str, str], Path]) -> None:
    urls, _ = agents
    async with connect("http", TraceRecorder(trace_dir=None), url=urls["J2"]) as client:
        result = await client.call_tool("retask_asset", {"asset_id": "UAS-1", "nai_id": "NAI-05", "reason": "test"})
    assert result.is_error is True
    assert "DEGRADED" in " ".join(b.text for b in result.content if isinstance(b, TextContent))


# --- the UI's Scenario tab (its JSON API) ------------------------------------------
@pytest.fixture(scope="module")
def ui_url() -> Iterator[str]:
    port = find_free_port()
    proc = start_process(["-m", "workbench", "--no-browser", "--port", str(port)], port)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        stop_process(proc)


def test_ui_scenario_run_with_human_decision(ui_url: str) -> None:
    """The Scenario tab's API: start J2-J6, pause for a human, record the decision, stop."""
    ports = dict(zip(ROLES, find_free_ports(len(ROLES))))
    with httpx2.Client(base_url=ui_url, timeout=60) as http:
        started = http.post("/api/scenario/start", json={"ports": ports})
        assert started.status_code == 200, started.text
        assert started.json()["marking"] == MARKING
        # Only one run at a time.
        assert http.post("/api/scenario/start", json={"ports": ports}).status_code == 409

        def wait_for(status: str) -> dict:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                snap = http.get("/api/scenario").json()
                if snap["status"] == status:
                    return snap
                assert snap["status"] != "failed", snap["error"]
                time.sleep(0.2)
            raise AssertionError(f"scenario never reached {status}")

        waiting = wait_for("awaiting_decision")
        assert waiting["pending"]["status"] == "PENDING_HUMAN_DECISION"
        assert waiting["approval_key"].startswith("ed25519:")  # slice 4b: the fingerprint, never the key
        assert waiting["pending"]["evidence"]["confidence"] == "high"
        # The irreversible step has not been called yet.
        assert "decide_engagement" not in [h["tool"] for h in waiting["hops"]]
        # A decision needs a named person.
        assert http.post("/api/scenario/decide", json={"decision": "approve", "approver": ""}).status_code == 400

        http.post("/api/scenario/decide", json={"decision": "reject", "approver": "Watch officer"})
        done = wait_for("finished")
        assert done["decision"] == {"decision": "reject", "approver": "Watch officer"}
        assert done["summary"]["decision"]["status"] == "REJECTED"
        # Slice 4b: the rejection was signed with the run's key and J3 verified it; every trace verifies.
        assert done["summary"]["decision"]["approval"]["key_fingerprint"] == waiting["approval_key"]
        checks = done["summary"]["trace_verification"]
        assert {"HOST", "J2", "J3", "GATEWAY"} <= set(checks) and all(c["ok"] for c in checks.values())
        hops = done["hops"]
        assert len(hops) == 22
        assert hops[-1]["tool"] == "decide_engagement" and hops[-1]["mode"] == "human_in_loop"
        assert done["agents_running"] is True

        stopped = http.post("/api/scenario/stop", json={}).json()
        assert stopped["agents_running"] is False


def test_ui_scenario_model_driver(ui_url: str) -> None:
    """Slice 3 from the UI: the model driver (scripted provider) stops at the same human gate."""
    ports = dict(zip(ROLES, find_free_ports(len(ROLES))))
    with httpx2.Client(base_url=ui_url, timeout=60) as http:
        assert http.post("/api/scenario/start", json={"driver": "oracle"}).status_code == 400
        snap = http.get("/api/scenario").json()
        assert snap["model"]["ok"] is True and "api_key" not in json.dumps(snap["model"]).replace("api_key_env", "")

        assert http.post("/api/scenario/start", json={"driver": "model", "probe": "yes"}).status_code == 400
        started = http.post("/api/scenario/start", json={"ports": ports, "driver": "model", "probe": True})
        assert started.status_code == 200, started.text
        deadline = time.monotonic() + 60
        while (snap := http.get("/api/scenario").json())["status"] != "awaiting_decision":
            assert snap["status"] != "failed", snap["error"]
            assert time.monotonic() < deadline, "never reached the human decision"
            time.sleep(0.2)
        assert snap["driver"] == "model"
        texts = [e["text"] for e in snap["events"]]
        assert any("withheld for a human: J3__decide_engagement" in t for t in texts)
        assert "decide_engagement" not in [h["tool"] for h in snap["hops"]]

        http.post("/api/scenario/decide", json={"decision": "skip", "approver": ""})
        deadline = time.monotonic() + 30
        while (snap := http.get("/api/scenario").json())["status"] != "finished":
            assert time.monotonic() < deadline
            time.sleep(0.2)
        assert snap["summary"]["decision"] is None
        assert Path(snap["run_dir"], "MODEL", "transcript.jsonl").is_file()
        # Slice 4a: the run went through the gateway, and the probes were refused.
        assert snap["gateway"] == 8800
        assert all(p["refused"] for p in snap["summary"]["probes"])
        assert [h["tool"] for h in snap["hops"] if h["refused"]] == ["retask_asset", "retask_asset"]
        http.post("/api/scenario/stop", json={})
