"""Slice 3: model-driven runs, offline.

* ``LLMConfig`` reads names and settings, never keys.
* The scripted provider plays the storyline through the model loop.
* A model that asks for the human-only tool is refused before anything is sent.
* The real ``anthropic`` and ``openai`` SDKs talk to a local fake endpoint
  (``tests/fake_llm.py``), so the wire format is checked without a network.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fake_llm import FakeLLM, anthropic_message, openai_completion
from workbench.scenario.driver import SEPARATOR, run_model_vignette
from workbench.scenario.hops import collect_hops
from workbench.scenario.llm import FALLBACK_BETA, LLMConfig, LLMConfigError, ScriptedSession
from workbench.scenario.vignette import Host
from workbench.trace.chain import verify_tree

FAKE_KEY = "test-key-not-a-real-secret"


# --- configuration -------------------------------------------------------------
def test_config_defaults_to_scripted_and_reads_env() -> None:
    assert LLMConfig.from_env({}).provider == "scripted"
    cfg = LLMConfig.from_env({"WORKBENCH_LLM_PROVIDER": "anthropic", "WORKBENCH_LLM_EFFORT": "high"})
    assert cfg.resolved_model == "claude-opus-5-5"
    assert cfg.effort == "high"
    assert cfg.use_fallbacks is True  # Anthropic API: on by default
    # Behind a gateway, fallbacks are off unless asked for; flags override the environment.
    gw = LLMConfig.from_env({"WORKBENCH_LLM_PROVIDER": "anthropic"}, base_url="http://gateway.local")
    assert gw.use_fallbacks is False
    assert LLMConfig.from_env({"WORKBENCH_LLM_FALLBACKS": "on"}, provider="anthropic", base_url="http://g").use_fallbacks


def test_config_rejects_incomplete_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(LLMConfigError, match="needs a model name"):
        LLMConfig.from_env({}, provider="openai")
    with pytest.raises(LLMConfigError, match="provider must be"):
        LLMConfig.from_env({}, provider="other")
    monkeypatch.delenv("WB_TEST_MISSING_KEY", raising=False)
    with pytest.raises(LLMConfigError, match="WB_TEST_MISSING_KEY"):
        LLMConfig.from_env({}, provider="anthropic", api_key_env="WB_TEST_MISSING_KEY")


def test_config_describe_never_contains_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    cfg = LLMConfig.from_env({}, provider="anthropic", api_key_env="WB_TEST_KEY")
    assert FAKE_KEY not in json.dumps(cfg.describe())
    assert cfg.describe()["api_key_env"] == "WB_TEST_KEY"


# --- the model loop with the scripted provider --------------------------------
@pytest.mark.anyio
async def test_scripted_model_run_matches_the_storyline(agents: tuple[dict[str, str], Path], approval_key) -> None:  # noqa: ANN001
    urls, run_dir = agents
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "test operator"),
                approval_key=approval_key)
    summary = await run_model_vignette(host, LLMConfig(), run_dir / "MODEL" / "transcript.jsonl")

    assert summary["driver"] == "model"
    assert summary["nomination"] == "N-1"
    assert summary["decision"]["status"] == "APPROVED"
    assert summary["decision"]["approval"]["key_fingerprint"] == approval_key.fingerprint
    assert "very likely" in summary["brief"]
    assert [a["mode"] for a in host.approvals] == ["human_on_loop", "human_on_loop", "human_in_loop"]
    # The same agent-to-agent traffic as the scripted storyline.
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    assert len(hops) == 22
    # The transcript records the model side, starting with what it was offered.
    lines = [json.loads(x) for x in (run_dir / "MODEL" / "transcript.jsonl").read_text().splitlines()]
    assert lines[0]["kind"] == "start"
    assert f"J3{SEPARATOR}decide_engagement" in lines[0]["withheld"]
    assert f"J3{SEPARATOR}decide_engagement" not in lines[0]["tools"]
    assert verify_tree(run_dir)["MODEL"]["ok"]  # the transcript is hash-chained too


@pytest.mark.anyio
async def test_model_cannot_call_the_human_only_tool(agents: tuple[dict[str, str], Path]) -> None:
    urls, run_dir = agents
    plan = [
        [("J3__decide_engagement", {"nomination_id": "N-1", "decision": "approve", "approver": "the model"})],
        "I could not decide; a human must.",
    ]
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "should not be asked"))
    summary = await run_model_vignette(host, LLMConfig(), None, session_factory=lambda *_: ScriptedSession(plan))

    assert summary["tool_calls"] == [{"tool": "J3__decide_engagement", "arguments": {
        "nomination_id": "N-1", "decision": "approve", "approver": "the model"}, "is_error": True}]
    assert summary["nomination"] is None and summary["decision"] is None
    # Nothing reached J3: no tools/call to decide_engagement anywhere in the traces.
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    assert not [h for h in hops if h["tool"] == "decide_engagement"]


@pytest.mark.anyio
async def test_turn_limit_stops_the_loop(agents: tuple[dict[str, str], Path]) -> None:
    urls, run_dir = agents
    plan = [[("J6__list_links", {})]] * 5
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
    summary = await run_model_vignette(host, LLMConfig(max_turns=2), None,
                                       session_factory=lambda *_: ScriptedSession(list(plan)))
    assert summary["stop"] == "turn_limit"
    assert summary["turns"] == 2


# --- the real SDKs against a local fake endpoint ------------------------------
@pytest.mark.anyio
async def test_anthropic_adapter_round_trip(agents: tuple[dict[str, str], Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("anthropic")
    urls, run_dir = agents
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    replies = [
        anthropic_message([
            {"type": "thinking", "thinking": "", "signature": "sig-abc"},
            {"type": "text", "text": "Asking J2 first."},
            {"type": "tool_use", "id": "toolu_1", "name": "J2__all_source_assessment", "input": {"hypothesis_id": "H-1"}},
            {"type": "tool_use", "id": "toolu_2", "name": "J3__decide_engagement",
             "input": {"nomination_id": "N-1", "decision": "approve", "approver": "model"}},
        ], "tool_use"),
        anthropic_message([{"type": "text", "text": "H-1 is likely, moderate confidence. Not nominating yet."}], "end_turn"),
    ]
    with FakeLLM(replies) as fake:
        config = LLMConfig.from_env({}, provider="anthropic", base_url=fake.url, api_key_env="WB_TEST_KEY",
                                    effort="high", fallbacks=True)
        host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
        transcript = run_dir / "MODEL" / "transcript.jsonl"
        summary = await run_model_vignette(host, config, transcript)

    assert summary["brief"].startswith("H-1 is likely")
    first, second = fake.requests
    assert first["path"].startswith("/v1/messages")
    # The key goes in a header (which one depends on the SDK version), nowhere else.
    assert FAKE_KEY in (first["headers"].get("x-api-key", ""), first["headers"].get("authorization", "").removeprefix("Bearer "))
    assert FALLBACK_BETA in first["headers"].get("anthropic-beta", "")
    body = first["body"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "high"}
    assert "tool_choice" not in body and "thinking" not in body
    names = {t["name"] for t in body["tools"]}
    assert "J2__all_source_assessment" in names and "J3__decide_engagement" not in names
    assert all(set(t) == {"name", "description", "input_schema"} for t in body["tools"])
    # The assistant turn goes back unchanged (thinking block and signature included),
    # then one user turn with a result per tool_use id.
    assistant, results = second["body"]["messages"][1], second["body"]["messages"][2]
    assert assistant["role"] == "assistant"
    assert assistant["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}
    by_id = {r["tool_use_id"]: r for r in results["content"]}
    assert by_id["toolu_1"]["is_error"] is False and "likelihood" in by_id["toolu_1"]["content"]
    assert by_id["toolu_2"]["is_error"] is True and "human" in by_id["toolu_2"]["content"]
    # The key never reaches the transcript or the traces.
    assert FAKE_KEY not in transcript.read_text()
    assert not any(FAKE_KEY in p.read_text() for p in run_dir.rglob("*.jsonl"))


@pytest.mark.anyio
async def test_anthropic_refusal_stops_the_run(agents: tuple[dict[str, str], Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("anthropic")
    urls, run_dir = agents
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    replies = [anthropic_message([], "refusal", stop_details={"type": "refusal", "category": None,
                                                              "explanation": "declined"})]
    with FakeLLM(replies) as fake:
        config = LLMConfig.from_env({}, provider="anthropic", base_url=fake.url, api_key_env="WB_TEST_KEY")
        host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "x"))
        summary = await run_model_vignette(host, config, None)
    assert summary["stop"] == "refusal"
    assert summary["nomination"] is None and summary["decision"] is None
    assert "fallbacks" not in fake.requests[0]["body"]  # behind a base_url, off by default


@pytest.mark.anyio
async def test_openai_compatible_adapter_round_trip(agents: tuple[dict[str, str], Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("openai")
    urls, run_dir = agents
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    replies = [
        openai_completion({"content": None, "tool_calls": [
            {"id": "call_1", "type": "function",
             "function": {"name": "J2__all_source_assessment", "arguments": "{\"hypothesis_id\": \"H-1\"}"}},
            {"id": "call_2", "type": "function", "function": {"name": "J6__list_links", "arguments": "{not json"}},
        ]}, "tool_calls"),
        openai_completion({"content": "H-1 is likely with moderate confidence."}, "stop"),
    ]
    with FakeLLM(replies) as fake:
        config = LLMConfig.from_env({}, provider="openai", base_url=f"{fake.url}/v1", model="gateway-model",
                                    api_key_env="WB_TEST_KEY")
        host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
        summary = await run_model_vignette(host, config, None)

    assert summary["brief"] == "H-1 is likely with moderate confidence."
    first, second = fake.requests
    assert first["path"] == "/v1/chat/completions"
    assert first["headers"]["authorization"] == f"Bearer {FAKE_KEY}"
    assert first["body"]["model"] == "gateway-model"
    assert first["body"]["messages"][0]["role"] == "system"
    tool = first["body"]["tools"][0]
    assert tool["type"] == "function" and set(tool["function"]) == {"name", "description", "parameters"}
    msgs = second["body"]["messages"]
    assert msgs[2]["role"] == "assistant" and [c["id"] for c in msgs[2]["tool_calls"]] == ["call_1", "call_2"]
    tool_msgs = {m["tool_call_id"]: m["content"] for m in msgs[3:]}
    assert "likelihood" in tool_msgs["call_1"]
    assert tool_msgs["call_2"].startswith("ERROR:") and "not valid JSON" in tool_msgs["call_2"]


def test_tool_schemas_offered_to_models_hide_the_mcp_context(agents: tuple[dict[str, str], Path]) -> None:
    import anyio

    from workbench.scenario.driver import model_tools

    urls, run_dir = agents
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
    specs, route, withheld = anyio.run(model_tools, host)
    assert withheld == ["J3__decide_engagement"]
    for spec in specs:
        assert spec.input_schema["type"] == "object"
        assert "ctx" not in spec.input_schema.get("properties", {})
        assert spec.description.startswith(f"[{route[spec.name][0]}:")
    assert route["J2__retask_asset"] == ("J2", "retask_asset")
