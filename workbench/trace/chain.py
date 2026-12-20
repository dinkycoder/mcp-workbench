"""Tamper-evident JSONL: a hash chain over trace records (slice 4b).

Every record carries two extra fields:

* ``prev_hash``: the ``hash`` of the record before it (64 zeros for the first);
* ``hash``: SHA-256 of the record's canonical JSON (sorted keys, no
  whitespace), computed over every field except ``hash`` itself, so it
  covers ``prev_hash`` too.

Because each hash covers the previous one, changing, deleting or reordering
any record breaks the chain at that point, and ``verify_lines`` says where.

What a chain does NOT do: someone who can rewrite the whole file can
recompute every hash after their edit, and dropping records from the END
leaves a shorter chain that still verifies. Real systems close those gaps by
signing the latest hash or copying it somewhere the writer cannot change.
This is a teaching control, not accredited audit logging.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: ``prev_hash`` of the first record in a chain.
GENESIS = "0" * 64


def canonical_json(obj: Any) -> bytes:
    """The one byte form a record is hashed in: sorted keys, no whitespace, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def record_hash(record: dict[str, Any]) -> str:
    """SHA-256 (hex) of a record's canonical JSON, leaving out its own ``hash``."""
    return hashlib.sha256(canonical_json({k: v for k, v in record.items() if k != "hash"})).hexdigest()


class Chain:
    """Seals records one after another. Thread-safe.

    ``seal`` gives a record ``seq`` (1, 2, 3 ... unless it already has one),
    ``prev_hash`` and ``hash``, in place, and returns it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._head = GENESIS
        self._seq = 0

    def seal(self, record: dict[str, Any], write: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        """Chain ``record``; if ``write`` is given, call it under the same lock,
        so the order in the file is the order of the chain."""
        with self._lock:
            self._seq += 1
            record.setdefault("seq", self._seq)
            record["prev_hash"] = self._head
            record["hash"] = record_hash(record)
            self._head = record["hash"]
            if write is not None:
                write(record)
        return record

    @property
    def head(self) -> str:
        """The latest record's hash (``GENESIS`` before the first)."""
        with self._lock:
            return self._head


class ChainedLog:
    """An append-only JSONL file whose records are chained. One writer per file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.chain = Chain()
        path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        return self.chain.seal(record, self._write)

    def _write(self, record: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


@dataclass
class Verdict:
    """The result of checking one chained file."""

    ok: bool
    records: int
    seq: int | None = None      # the first seq that fails
    problem: str | None = None  # edited | removed | reordered | not chained | not JSON
    detail: str | None = None
    head: str | None = None     # the last good hash

    def describe(self) -> str:
        if self.ok:
            return f"OK ({self.records} records)"
        where = f"seq {self.seq}: " if self.seq is not None else ""
        return f"FAILED at {where}{self.problem}. {self.detail}"

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "records": self.records, "seq": self.seq, "problem": self.problem,
                "detail": self.detail, "summary": self.describe()}


def verify_lines(lines: Iterable[str]) -> Verdict:
    """Recompute the chain over JSONL lines and report the first break.

    Checks, in order, for each record: it parses and has ``prev_hash`` and
    ``hash``; its ``seq`` is the next one expected (otherwise a record was
    removed, or records were reordered); its content still matches its
    ``hash`` (otherwise it was edited); and its ``prev_hash`` matches the
    record before it (otherwise the record before was edited and re-hashed).
    """
    records: list[dict[str, Any]] = []
    for n, line in enumerate((ln for ln in lines if ln.strip()), start=1):
        try:
            rec = json.loads(line)
        except ValueError:
            return Verdict(False, len(records), None, "not JSON", f"Line {n} is not a JSON object.")
        if not isinstance(rec, dict):
            return Verdict(False, len(records), None, "not JSON", f"Line {n} is not a JSON object.")
        records.append(rec)

    prev = GENESIS
    expected = 1
    for i, rec in enumerate(records):
        if "hash" not in rec or "prev_hash" not in rec:
            return Verdict(False, i, rec.get("seq"), "not chained",
                           "The record has no prev_hash/hash (written before slice 4b, or stripped).", prev)
        seq = rec.get("seq")
        if seq != expected:
            later = {r.get("seq") for r in records[i + 1:]}
            if expected in later:
                return Verdict(False, i, expected, "reordered",
                               f"Found seq {seq} where seq {expected} belongs; seq {expected} appears later.", prev)
            return Verdict(False, i, expected, "removed",
                           f"Seq {expected} is missing: the next record present is seq {seq}.", prev)
        if record_hash(rec) != rec["hash"]:
            return Verdict(False, i, seq, "edited", "The record's content no longer matches its hash.", prev)
        if rec["prev_hash"] != prev:
            if i == 0:
                return Verdict(False, i, seq, "removed",
                               "The first record does not start the chain (prev_hash is not 64 zeros).", prev)
            return Verdict(False, i, expected - 1, "edited",
                           f"Seq {expected - 1} was changed and re-hashed: seq {seq} still links to the original.", prev)
        prev = rec["hash"]
        expected += 1
    return Verdict(True, len(records), head=prev)


def verify_file(path: Path) -> Verdict:
    """``verify_lines`` over a file."""
    with path.open(encoding="utf-8") as fh:
        return verify_lines(fh)


def verify_tree(root: Path) -> dict[str, dict[str, Any]]:
    """Verify every ``*.jsonl`` under ``root``, grouped by first sub-directory (participant).

    Returns ``{participant: {"ok", "files", "records", "summary", "failures"}}``,
    e.g. ``{"HOST": {...}, "J2": {...}, "GATEWAY": {...}}``.
    """
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(root.rglob("*.jsonl")):
        rel = path.relative_to(root)
        who = rel.parts[0] if len(rel.parts) > 1 else "."
        entry = out.setdefault(who, {"ok": True, "files": 0, "records": 0, "failures": []})
        verdict = verify_file(path)
        entry["files"] += 1
        entry["records"] += verdict.records
        if not verdict.ok:
            entry["ok"] = False
            entry["failures"].append({"file": rel.as_posix(), **verdict.as_dict()})
    for entry in out.values():
        entry["summary"] = (f"{entry['records']} records in {entry['files']} file(s)" if entry["ok"]
                            else f"FAILED: {entry['failures'][0]['file']} {entry['failures'][0]['summary']}")
    return out
