"""Slice 4a: per-agent identity and the policy gateway."""

from __future__ import annotations

import base64

import time
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from workbench.netutil import find_free_ports
from workbench.scenario import ROLES
from workbench.scenario.acl import check
from workbench.scenario.agents import APPROVAL_KEY
from workbench.trace.chain import verify_tree
from workbench.scenario.driver import run_model_vignette
from workbench.scenario.hops import collect_hops
from workbench.scenario.identity import (
    AGENT_HEADER,
    MAX_SKEW_SECONDS,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    generate_keys,
    sign,
    verify_caller,
)
from workbench.scenario.llm import LLMConfig
from workbench.scenario.probes import run_probes
from workbench.scenario.processes import Launch, launch
from workbench.scenario.vignette import Host, run_vignette

BODY = b'{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_links"}}'


def _signed_headers(keys: dict[str, bytes], agent: str, ts: float, body: bytes = BODY,
                    path: str = "/J6/mcp") -> dict[str, str]:
    stamp = f"{ts:.3f}"
    return {AGENT_HEADER.lower(): agent, TIMESTAMP_HEADER.lower(): stamp, "mcp-method": "tools/call",
            "mcp-name": "list_links",
            SIGNATURE_HEADER.lower(): sign(keys[agent], agent, stamp, "POST", path, "tools/call", "list_links", body)}


# --- identity ------------------------------------------------------------------
def test_signature_binds_caller_target_tool_and_body() -> None:
    keys = generate_keys(["HOST", *ROLES])
    headers = _signed_headers(keys, "J2", time.time())
    assert verify_caller(keys, headers, "POST", "/J6/mcp", BODY) == ("J2", None)
    # Another body, another target path, a stale clock or an unknown agent all fail.
    assert verify_caller(keys, headers, "POST", "/J6/mcp", BODY.replace(b"list_links", b"list_cyber"))[0] is None
    assert verify_caller(keys, headers, "POST", "/J2/mcp", BODY)[0] is None
    stale = _signed_headers(keys, "J2", time.time() - MAX_SKEW_SECONDS - 5)
    assert "window" in verify_caller(keys, stale, "POST", "/J6/mcp", BODY)[1]
    forged = {**headers, AGENT_HEADER.lower(): "J9"}
    assert "unknown agent" in verify_caller(keys, forged, "POST", "/J6/mcp", BODY)[1]
    # Signed with J3's key but claiming to be J2.
    other = generate_keys(["HOST", *ROLES])
    assert "bad signature" in verify_caller(other, headers, "POST", "/J6/mcp", BODY)[1]


def test_access_policy_is_default_deny() -> None:
    assert check("J2", "J6", "tools/call", "list_links", {}) is None
    assert check("J4", "J2", "tools/call", "all_source_assessment", {}) is None
    assert check("J4", "J2", "tools/call", "retask_asset", {}) == "policy: J4 may not call J2.retask_asset"
    assert check("J6", "J2", "tools/list", None, {}) == "policy: J6 has no grant on J2"
    assert check("J4", "J2", "tools/list", None, {}) is None  # discovery is fine with any grant
    assert "approval" in check("HOST", "J3", "tools/call", "decide_engagement", {})
    assert check("HOST", "J3", "tools/call", "decide_engagement", {APPROVAL_KEY: {"approver": "x"}}) is None


# --- end to end through the gateway --------------------------------------------
@pytest.fixture
def gated(tmp_path: Path) -> Iterator[tuple[Launch, Path]]:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    *agent_ports, gateway_port = find_free_ports(len(ROLES) + 1)
    running = launch("127.0.0.1", dict(zip(ROLES, agent_ports)), 7, run_dir, gateway_port)
    try:
        yield running, run_dir
    finally:
        running.stop()


@pytest.mark.anyio
async def test_storyline_runs_through_the_gateway(gated: tuple[Launch, Path]) -> None:
    running, run_dir = gated
    host = Host(running.urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "test operator"),
                signer=running.host_signer, approval_key=running.approval_key)
    summary = await run_vignette(host)
    assert summary["decision"]["status"] == "APPROVED"
    assert summary["decision"]["approval"]["key_fingerprint"] == running.approval_key.fingerprint

    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in running.urls.items()})
    assert len(hops) == 22 and not any(h["refused"] for h in hops)
    assert all(u.startswith(f"http://127.0.0.1:{running.gateway_port}/") for u in running.urls.values())
    decisions = (run_dir / "GATEWAY" / "decisions.jsonl").read_text()
    assert '"allowed": false' not in decisions

    results = await run_probes(running.urls, running.direct_urls, running.keys, summary["correlation_id"],
                               run_dir / "PROBE", lambda _l: None, run_dir / "GATEWAY" / "decisions.jsonl")
    assert [r["refused"] for r in results] == [True, True, True, True]
    assert results[0]["reason"] == "policy: J4 may not call J2.retask_asset"
    assert results[1]["reason"].startswith("identity: unsigned")
    assert results[2]["reason"].startswith("header mismatch: Mcp-Name")
    assert "not forwarded by the gateway" in results[3]["reason"]
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in running.urls.items()})
    refused = [h for h in hops if h["refused"]]
    assert [(h["from"], h["to"], h["tool"]) for h in refused] == [("J4", "J2", "retask_asset"), ("J3", "J2", "retask_asset")]

    # No key and no signature is written anywhere in the run directory.
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in run_dir.rglob("*") if p.is_file())
    assert not any(key.hex() in text for key in running.keys.values())
    private = running.approval_key.private.private_bytes_raw()
    assert private.hex() not in text and base64.b64encode(private).decode() not in text
    # Slice 4b: every participant's trace, the gateway's decisions included, verifies.
    verified = verify_tree(run_dir)
    assert {"HOST", "J2", "J3", "J4", "J5", "GATEWAY", "PROBE"} <= set(verified)
    assert all(v["ok"] for v in verified.values()), verified
    assert '"x-workbench-signature": "<redacted>"' in text.lower()


@pytest.mark.anyio
async def test_model_driven_run_through_the_gateway(gated: tuple[Launch, Path]) -> None:
    running, run_dir = gated
    host = Host(running.urls, run_dir / "HOST", lambda _l: None, lambda _n: None, signer=running.host_signer)
    summary = await run_model_vignette(host, LLMConfig(), None)
    assert summary["nomination"] == "N-1" and summary["decision"] is None
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in running.urls.items()})
    assert len(hops) == 21  # the storyline without the decision


def test_gateway_refuses_bad_signatures_and_unsigned_clients(gated: tuple[Launch, Path]) -> None:
    running, _ = gated
    url = running.urls["J6"]
    stale = _signed_headers(running.keys, "J2", time.time() - 600)
    with httpx2.Client(timeout=10) as http:
        r = http.post(url, content=BODY, headers={**stale, "content-type": "application/json"})
        assert r.status_code == 403 and "window" in r.json()["error"]
        r = http.post(url, content=BODY, headers={"content-type": "application/json"})
        assert r.status_code == 403 and r.json()["refused_by"] == "gateway"
        # Straight to the agent's own port, even correctly signed for it: refused by the agent.
        direct = running.direct_urls["J6"]
        r = http.post(direct, content=BODY, headers={**_signed_headers(running.keys, "J2", time.time(), path="/mcp"),
                                                       "content-type": "application/json"})
        assert r.status_code == 403 and r.json()["refused_by"] == "agent"
