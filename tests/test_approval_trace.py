"""Slice 4b: signed human approvals and tamper-evident (hash-chained) traces."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mcp.types import TextContent

from workbench.client import connect
from workbench.scenario import CORRELATION_KEY
from workbench.scenario.agents import APPROVAL_KEY
from workbench.scenario.approval import ApprovalKey, evidence_hash, verify_approval
from workbench.scenario.vignette import Host, run_vignette
from workbench.trace import TraceRecorder
from workbench.trace.__main__ import main as trace_main
from workbench.trace.chain import GENESIS, record_hash, verify_file, verify_lines

EVIDENCE = {"likelihood": "very likely", "probability": 0.88, "confidence": "high",
            "reports": [{"id": "R-7", "rating": "B2"}]}
CALL = {"nomination_id": "N-1", "decision": "approve", "approver": "Watch officer"}


def _signed(key: ApprovalKey, **changes: Any) -> dict[str, Any]:
    args = {**CALL, **{k: v for k, v in changes.items() if k in CALL}}
    return key.sign(evidence=changes.get("evidence", EVIDENCE), **args)


# --- approvals: unit -------------------------------------------------------------
def test_a_valid_signed_approval_is_accepted() -> None:
    key = ApprovalKey.generate()
    record = _signed(key)
    assert verify_approval(key.public_b64, record, evidence=EVIDENCE, **CALL) is None
    assert record["algorithm"] == "Ed25519" and record["key_fingerprint"] == key.fingerprint
    assert record["evidence_sha256"] == evidence_hash(EVIDENCE)
    assert repr(key) == "ApprovalKey()"  # the private key never shows up in logs


@pytest.mark.parametrize("field,value", [
    ("decision", "reject"), ("approver", "Someone else"), ("nomination_id", "N-2"),
])
def test_a_call_that_differs_from_the_signed_approval_is_refused(field: str, value: str) -> None:
    key = ApprovalKey.generate()
    why = verify_approval(key.public_b64, _signed(key), evidence=EVIDENCE, **{**CALL, field: value})
    assert why is not None and field in why


@pytest.mark.parametrize("field,value", [
    ("decision", "reject"), ("approver", "Someone else"), ("nomination_id", "N-2"),
    ("decided_at", "2026-01-01T00:00:00+00:00"), ("evidence_sha256", "0" * 64),
])
def test_an_altered_approval_record_fails_its_signature(field: str, value: str) -> None:
    key = ApprovalKey.generate()
    record = {**_signed(key), field: value}
    why = verify_approval(key.public_b64, record, evidence=EVIDENCE, **{**CALL, **({field: value} if field in CALL else {})})
    assert why is not None and "signature does not verify" in why


def test_an_approval_for_other_evidence_is_refused() -> None:
    key = ApprovalKey.generate()
    shown = {**EVIDENCE, "probability": 0.95}  # the person saw something else
    why = verify_approval(key.public_b64, _signed(key, evidence=shown), evidence=EVIDENCE, **CALL)
    assert why is not None and "different evidence" in why


def test_unsigned_and_foreign_approvals_are_refused() -> None:
    key, other = ApprovalKey.generate(), ApprovalKey.generate()
    unsigned = {k: v for k, v in _signed(key).items() if k != "signature"}
    assert "unsigned" in (verify_approval(key.public_b64, unsigned, evidence=EVIDENCE, **CALL) or "")
    assert "not the operator console's key" in (verify_approval(key.public_b64, _signed(other), evidence=EVIDENCE, **CALL) or "")
    forged = {**_signed(other), "key_fingerprint": key.fingerprint}  # claims the right key
    assert "signature does not verify" in (verify_approval(key.public_b64, forged, evidence=EVIDENCE, **CALL) or "")
    assert verify_approval(None, _signed(key), evidence=EVIDENCE, **CALL) is not None
    assert verify_approval(key.public_b64, None, evidence=EVIDENCE, **CALL) is not None


# --- approvals: end to end through J3 ----------------------------------------------
@pytest.mark.anyio
async def test_j3_accepts_only_a_genuine_signed_approval(agents: tuple[dict[str, str], Path], approval_key: ApprovalKey) -> None:
    urls, run_dir = agents
    shown: list[dict[str, Any]] = []
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda nom: shown.append(nom), approval_key=approval_key)
    summary = await run_vignette(host)  # the decider returns None: N-1 stays pending
    nom = shown[0]
    assert summary["decision"] is None

    async def decide(record: Any, **changes: str) -> tuple[bool, str, dict[str, Any]]:
        args = {"nomination_id": nom["id"], "decision": "approve", "approver": "Watch officer", **changes}
        meta = {CORRELATION_KEY: "test-4b", **({APPROVAL_KEY: record} if record is not None else {})}
        async with connect("http", TraceRecorder(trace_dir=None), url=urls["J3"]) as client:
            result = await client.call_tool("decide_engagement", args, meta=meta)
        text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
        return bool(result.is_error), text, dict(result.structured_content or {})

    good = approval_key.sign(nomination_id=nom["id"], decision="approve", approver="Watch officer", evidence=nom["evidence"])
    refusals = [
        (None, {}, "no human approval record"),
        ({k: v for k, v in good.items() if k != "signature"}, {}, "unsigned"),
        (ApprovalKey.generate().sign(nomination_id=nom["id"], decision="approve", approver="Watch officer",
                                     evidence=nom["evidence"]), {}, "not the operator console's key"),
        (good, {"decision": "reject"}, "decision"),
        (good, {"approver": "Someone else"}, "approver"),
        ({**good, "decision": "reject"}, {"decision": "reject"}, "signature does not verify"),
        (approval_key.sign(nomination_id=nom["id"], decision="approve", approver="Watch officer",
                           evidence={**nom["evidence"], "confidence": "low"}), {}, "different evidence"),
    ]
    for record, changes, reason in refusals:
        is_error, text, _ = await decide(record, **changes)
        assert is_error and reason in text, (reason, text)

    is_error, text, product = await decide(good)
    assert not is_error, text
    assert product["data"]["status"] == "APPROVED"
    assert product["data"]["approval"]["signature"] == good["signature"]
    # A second use of the same approval is refused: the nomination is no longer pending.
    is_error, text, _ = await decide(good)
    assert is_error and "already decided" in text


# --- tamper-evident traces ------------------------------------------------------
def _fresh_trace(tmp_path: Path, n: int = 6) -> Path:
    recorder = TraceRecorder(trace_dir=tmp_path)
    for i in range(1, n + 1):
        recorder.record(direction="client->server", transport="http",
                        payload={"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "x", "arguments": {"i": i}}})
    assert recorder.file_path is not None
    return recorder.file_path


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_every_record_is_chained(tmp_path: Path) -> None:
    lines = [json.loads(x) for x in _lines(_fresh_trace(tmp_path))]
    assert lines[0]["prev_hash"] == GENESIS
    for before, after in zip(lines, lines[1:]):
        assert after["prev_hash"] == before["hash"]
    assert all(r["hash"] == record_hash(r) for r in lines)
    verdict = verify_file(_fresh_trace(tmp_path / "b"))
    assert verdict.ok and verdict.records == 6


def test_verify_finds_an_edited_record(tmp_path: Path) -> None:
    lines = _lines(_fresh_trace(tmp_path))
    rec = json.loads(lines[2])  # seq 3
    rec["payload"]["params"]["arguments"]["i"] = 99
    lines[2] = json.dumps(rec)
    verdict = verify_lines(lines)
    assert (verdict.ok, verdict.seq, verdict.problem) == (False, 3, "edited")


def test_verify_finds_an_edited_and_rehashed_record(tmp_path: Path) -> None:
    lines = _lines(_fresh_trace(tmp_path))
    rec = json.loads(lines[2])  # seq 3, edited and its own hash recomputed
    rec["method"] = "tools/list"
    rec["hash"] = record_hash(rec)
    lines[2] = json.dumps(rec)
    verdict = verify_lines(lines)
    assert (verdict.ok, verdict.seq, verdict.problem) == (False, 3, "edited")


def test_verify_finds_a_removed_record(tmp_path: Path) -> None:
    lines = _lines(_fresh_trace(tmp_path))
    del lines[3]  # seq 4
    verdict = verify_lines(lines)
    assert (verdict.ok, verdict.seq, verdict.problem) == (False, 4, "removed")
    first = verify_lines(_lines(_fresh_trace(tmp_path / "b"))[1:])
    assert (first.ok, first.seq, first.problem) == (False, 1, "removed")


def test_verify_finds_swapped_records(tmp_path: Path) -> None:
    lines = _lines(_fresh_trace(tmp_path))
    lines[1], lines[4] = lines[4], lines[1]  # seq 2 and seq 5
    verdict = verify_lines(lines)
    assert (verdict.ok, verdict.seq, verdict.problem) == (False, 2, "reordered")


def test_verify_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = _fresh_trace(tmp_path / "good")
    assert trace_main(["verify", str(tmp_path / "good")]) == 0
    assert "1 of 1 file(s) verified" in capsys.readouterr().out
    bad = tmp_path / "bad.jsonl"
    lines = _lines(good)
    del lines[1]
    bad.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert trace_main(["verify", str(good), str(bad)]) == 1
    out = capsys.readouterr().out
    assert "FAILED at seq 2: removed" in out and "1 of 2 file(s) verified" in out
