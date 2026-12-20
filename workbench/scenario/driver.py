"""Slice 3: a model, not a script, chooses which directorate tools to call.

The scripted storyline (``vignette.py``) hard-codes the order of calls. Here
the host hands a model the directorates' tools and a task, and the model
decides what to call, in what order, and when it has enough. Everything else
stays the same, on purpose:

* Every call still goes through ``Host.call``: the same approval gate, the
  same correlation id, the same traces and swimlanes.
* The model never sees tools the host policy reserves for a human
  (``decide_engagement``). If it names one anyway, the driver refuses before
  anything is sent, and the host gate would refuse too (defence in depth).
* Human-on-the-loop tools (retasking, nominating) proceed and the operator is
  told, exactly as in the scripted run.
* After the model stops, if it nominated a target, the same human decision
  step as the scripted run follows. The model cannot skip it.

How MCP tools become model tools
--------------------------------
An MCP ``tools/list`` gives each tool a name, a description and a JSON Schema
for its arguments. That is exactly what a model API wants, so the driver
copies them across. Two adjustments: the name is prefixed with the
directorate (``J2__all_source_assessment``), because five agents expose tools
and the model must say whose tool it means; and the description starts with
the directorate's role, so the model knows who it is asking.

The model's side of the conversation (its text, its tool calls, refusals,
token usage) is written to ``MODEL/transcript.jsonl`` in the run directory,
next to the MCP traces. API keys never appear there.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from workbench.scenario import MARKING, ROLES
from workbench.scenario.llm import (
    LLMConfig, ModelSession, ModelTurn, PlanStep, ScriptedSession, ToolCall, ToolSpec, open_session,
)
from workbench.scenario.vignette import Host, ToolFailed, human_decision

SEPARATOR = "__"
MAX_RESULT_CHARS = 12000  # keep one tool result from flooding the model's context

SYSTEM_PROMPT = f"""You are a staff assistant working for the operations watch officer in a \
synthetic exercise headquarters. Every name, place, unit and report is fictional ({MARKING}).

You reach five directorate agents through tools named ROLE{SEPARATOR}tool:
{chr(10).join(f"- {role}: {desc}" for role, desc in ROLES.items())}

How to work:
- Base every judgement on what the tools return. Quote the likelihood words and confidence \
levels exactly as J2 gives them; do not invent your own numbers.
- If confidence is lower than the decision needs, find out why (feed quality, stale or \
contradicting reports, collection gaps) and whether collection could close the gap.
- Some actions are shown to the human operator as you take them (retasking an asset, \
nominating a target). Take them only when the evidence supports it and say why.
- You cannot decide on engagement. A human decides after you finish. Never claim that \
anything has been engaged or approved.
- When you are done, stop calling tools and write a short brief for the watch officer."""

TASK = """Answer PIR-1 for the watch officer: is there a Redland forward logistics node at NAI-04 \
(hypothesis H-1)?

1. Get J2's all-source assessment and understand what limits its confidence.
2. If collection could raise confidence, act on J2's recommendation.
3. Gather the staff estimates J3 needs for NAI-04 (J2, J4 and J5).
4. If the plan's decision-point conditions are met, nominate NAI-04 for engagement through J3 \
with a one-sentence rationale. If they are not met, do not nominate; say what is missing.

Finish with a brief of at most eight lines: the assessment (likelihood, confidence), what \
changed it, the staff estimates in one line each, and what you nominated or why not."""


def _scripted_plan() -> list[PlanStep]:
    """The slice 1 storyline, played through the model loop. Offline, no key.

    The final brief is computed from the results by ``_ScriptedWithBrief``.
    """

    def retask(results: dict[str, Any]) -> dict[str, Any]:
        gaps = results.get("J2__assess_collection_gaps", {})
        rec = next((r for r in gaps.get("recommendations", []) if r.get("to_nai") == "NAI-04"), None)
        if rec is None:
            return {"asset_id": "UAS-2", "nai_id": "NAI-04", "reason": "close the NAI-04 imagery gap"}
        return {"asset_id": rec["asset"], "nai_id": "NAI-04", "reason": rec["why"]}

    return [
        [("J2__list_requirements", {}), ("J2__all_source_assessment", {"hypothesis_id": "H-1"})],
        [("J2__assess_collection_gaps", {"pir_id": "PIR-1"})],
        [("J2__retask_asset", retask)],
        [("J2__all_source_assessment", {"hypothesis_id": "H-1"})],
        [("J3__request_staff_estimates", {"nai_id": "NAI-04"})],
        [("J3__nominate_for_engagement", {
            "nai_id": "NAI-04",
            "rationale": "H-1 very likely with high confidence after fresh imagery; DP-2 conditions met.",
        })],
    ]


class _Transcript:
    """Append-only JSONL record of the model side of the conversation."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, record: dict[str, Any]) -> None:
        if not self.path:
            return
        record = {"ts": datetime.now(UTC).isoformat(timespec="milliseconds"), "marking": MARKING, **record}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")


async def model_tools(host: Host) -> tuple[list[ToolSpec], dict[str, tuple[str, str]], list[str]]:
    """Turn every directorate's ``tools/list`` into model tools.

    Returns the specs, a map from model tool name to (role, MCP tool name), and
    the names withheld because the host reserves them for a human.
    """
    specs: list[ToolSpec] = []
    route: dict[str, tuple[str, str]] = {}
    withheld: list[str] = []
    for role in ROLES:
        for tool in await host.list_tools(role):
            name = f"{role}{SEPARATOR}{tool.name}"
            if host.mode_of(role, tool.name) == "human_in_loop":
                withheld.append(name)
                continue
            schema = dict(tool.input_schema or {"type": "object", "properties": {}})
            schema.setdefault("type", "object")
            specs.append(ToolSpec(name, f"[{role}: {ROLES[role]}] {tool.description or ''}".strip(), schema))
            route[name] = (role, tool.name)
    return specs, route, withheld


async def run_model_vignette(host: Host, config: LLMConfig, transcript_path: Path | None = None,
                             session_factory: Callable[[str, str, list[ToolSpec]], ModelSession] | None = None,
                             ) -> dict[str, Any]:
    """Let a model work the H-1 question, then hand any nomination to a human."""
    say = host.say
    transcript = _Transcript(transcript_path)
    summary: dict[str, Any] = {"correlation_id": host.correlation_id, "marking": MARKING,
                               "driver": "model", "model": config.describe()}

    specs, route, withheld = await model_tools(host)
    if session_factory is not None:
        session = session_factory(SYSTEM_PROMPT, TASK, specs)
    elif config.provider == "scripted":
        session = _ScriptedWithBrief()
    else:
        session = open_session(config, SYSTEM_PROMPT, TASK, specs)
    say(f"Model-driven run: {session.label}. {len(specs)} tools offered; "
        f"withheld for a human: {', '.join(withheld) or 'none'}.")
    transcript.write({"kind": "start", "model": config.describe(), "session": session.label,
                      "tools": [s.name for s in specs], "withheld": withheld,
                      "system": SYSTEM_PROMPT, "task": TASK})

    nomination: dict[str, Any] | None = None
    calls_made: list[dict[str, Any]] = []
    final_text = ""
    turns = 0
    stop = "end"
    while turns < config.max_turns:
        turns += 1
        turn = await session.step()
        stop = turn.stop
        transcript.write({"kind": "model_turn", "turn": turns, "stop": turn.stop, "text": turn.text,
                          "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in turn.tool_calls],
                          "notes": turn.notes, "usage": turn.usage})
        for note in turn.notes:
            say(f"   [model] {note}")
        if turn.text:
            final_text = turn.text
            if turn.tool_calls:  # thinking aloud between calls
                say(f"   [model] {turn.text}")
        if turn.stop != "tool_use":
            break

        results: list[tuple[ToolCall, str, bool]] = []
        for call in turn.tool_calls:
            text, is_error, data = await _run_call(host, route, withheld, call)
            results.append((call, text, is_error))
            calls_made.append({"tool": call.name, "arguments": call.arguments, "is_error": is_error})
            transcript.write({"kind": "tool_result", "turn": turns, "id": call.id, "name": call.name,
                              "is_error": is_error, "chars": len(text),
                              "text": text if is_error else None})
            if not is_error and call.name == f"J3{SEPARATOR}nominate_for_engagement":
                nomination = data
        session.add_tool_results(results)
    else:
        say(f"   [model] Stopped after {config.max_turns} turns (the turn limit).")
        stop = "turn_limit"

    summary.update({"turns": turns, "stop": stop, "tool_calls": calls_made, "brief": final_text})
    if stop == "refusal":
        say("   [model] The model declined to continue. Nothing further happens.")
    if final_text:
        say("Model brief:")
        for line in final_text.splitlines():
            if line.strip():
                say(f"   {line.rstrip()}")

    if nomination is None:
        say("No nomination was made, so there is nothing for a human to decide.")
        summary["nomination"] = None
        summary["decision"] = None
        return summary

    summary["nomination"] = nomination["id"]
    say("Human IN the loop (the model has stopped; only a person can decide)")
    await human_decision(host, nomination, summary)
    return summary


async def _run_call(host: Host, route: dict[str, tuple[str, str]], withheld: list[str],
                    call: ToolCall) -> tuple[str, bool, dict[str, Any] | None]:
    """Run one model tool call through the host. Returns (text for the model, is_error, data)."""
    if call.name in withheld:
        host.say(f"   [model] asked for {call.name}: refused, a human decides that.")
        return f"{call.name} is reserved for a human decision and is not available to you.", True, None
    if call.name not in route:
        return f"Unknown tool {call.name}.", True, None
    if call.arguments is None:
        return f"The arguments for {call.name} were not valid JSON: {call.raw_arguments[:200]}", True, None
    role, tool = route[call.name]
    host.say(f"   [model] -> {role}.{tool} {json.dumps(call.arguments)}")
    try:
        data = await host.call(role, tool, call.arguments)
    except ToolFailed as exc:
        host.say(f"   {exc}")
        return str(exc), True, None
    text = json.dumps(data)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + " ... [truncated by the host]"
    return text, False, data


class _ScriptedWithBrief:
    """The scripted plan plus a final brief computed from the results."""

    def __init__(self) -> None:
        self._inner = ScriptedSession(_scripted_plan())
        self.label = self._inner.label

    async def step(self) -> ModelTurn:
        if not self._inner.plan:
            res = self._inner.results
            a = res.get("J2__all_source_assessment", {}).get("assessment", {})
            nom = res.get("J3__nominate_for_engagement")
            nom_line = (f"Nominated NAI-04 ({nom['id']}); it awaits a human decision."
                        if isinstance(nom, dict) else "No nomination: J3's conditions were not met.")
            return ModelTurn(stop="end", text=(
                f"H-1 assessment: {a.get('likelihood', '?')} (p={a.get('probability', '?')}), "
                f"{a.get('confidence', '?')} confidence.\n{nom_line}"))
        return await self._inner.step()

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        self._inner.add_tool_results(results)
