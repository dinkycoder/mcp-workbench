"""Trace records and the recorder that stores them.

A *trace record* is one MCP message as it crossed the wire, plus the context
a learner needs to understand it. Every record is a plain JSON object with
this schema (``None`` fields are still present, for predictable parsing)::

    {
      "seq": 7,                              # 1, 2, 3 ... per recorder
      "ts": "2026-12-20T17:03:11.123Z",      # UTC, millisecond precision
      "direction": "client->server",         # or "server->client"
      "transport": "http",                   # "stdio" or "http"
      "kind": "request",                     # request | response | error | notification | http-ack | transport-error
      "method": "tools/call",                # for responses: the method of the request they answer
      "id": 3,                               # JSON-RPC id (None for notifications)
      "protocol_version": "2026-07-28",      # from _meta or the MCP-Protocol-Version header
      "payload": { ... },                    # the full JSON-RPC message
      "http": {                              # None on stdio
        "method": "POST",
        "url": "http://127.0.0.1:8765/mcp",
        "status": 200,
        "request_headers": {...},
        "response_headers": {...},
        "mcp_headers": {"MCP-Protocol-Version": "2026-07-28",
                         "Mcp-Method": "tools/call",
                         "Mcp-Name": "define_mcp_term"}
      },
      "prev_hash": "9f2c...",                # slice 4b: the previous record's hash
      "hash": "41ab..."                      # SHA-256 of this record (see trace/chain.py)
    }

The recorder keeps the newest records in an in-memory ring buffer (for the
UI) and appends every record to ``traces/<timestamp>.jsonl`` (for later).
Records are hash-chained (slice 4b), so ``python -m workbench.trace verify``
can tell whether a file was edited, cut or reordered after it was written.
"""

from __future__ import annotations

import json
import threading
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from workbench.trace.chain import Chain

Direction = Literal["client->server", "server->client"]
TransportName = Literal["stdio", "http"]
TraceRecord = dict[str, Any]

#: The MCP request headers a learner should look at, in display order.
MCP_HEADER_NAMES = ("MCP-Protocol-Version", "Mcp-Method", "Mcp-Name")

#: Where the 2026-07-28 protocol version lives inside a request's ``_meta``.
PROTOCOL_VERSION_META_KEY = "io.modelcontextprotocol/protocolVersion"

DEFAULT_TRACE_DIR = Path.cwd() / "traces"


def utc_timestamp() -> str:
    """ISO-8601 UTC timestamp with milliseconds, e.g. ``2026-12-20T17:03:11.123Z``."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def classify(payload: dict[str, Any]) -> str:
    """Name the JSON-RPC message shape (the core of reading any MCP trace).

    * has ``method`` and ``id``      -> request      (expects a reply)
    * has ``method``, no ``id``      -> notification (one-way)
    * has ``result``                 -> response
    * has ``error``                  -> error
    """
    if "method" in payload:
        return "request" if "id" in payload else "notification"
    if "error" in payload:
        return "error"
    return "response"


def extract_mcp_headers(headers: dict[str, str]) -> dict[str, str]:
    """Pick the MCP-defined headers out of an HTTP header mapping (case-insensitive)."""
    lowered = {k.lower(): v for k, v in headers.items()}
    found = {name: lowered[name.lower()] for name in MCP_HEADER_NAMES if name.lower() in lowered}
    # Custom per-argument headers from x-mcp-header annotations (SEP-2243).
    for key, value in headers.items():
        if key.lower().startswith("mcp-param-"):
            found[key] = value
    return found


class TraceRecorder:
    """Collects trace records: ring buffer + JSONL file + live listeners.

    Thread-safe, because the UI reads it from request handlers while the
    client's transport tasks write to it.
    """

    def __init__(
        self,
        capacity: int = 2000,
        trace_dir: Path | None = DEFAULT_TRACE_DIR,
    ) -> None:
        self._buffer: deque[TraceRecord] = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self._seq = 0
        self._listeners: list[Callable[[TraceRecord], None]] = []
        self._chain = Chain()  # slice 4b: prev_hash/hash on every record
        # (direction, request id) -> (method, protocol version), so a response
        # can say which request it answers and which version it was sent under.
        self._requests_by_id: dict[tuple[str, Any], tuple[str | None, str | None]] = {}
        self.trace_dir = trace_dir
        self.file_path: Path | None = None
        if trace_dir is not None:
            trace_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
            self.file_path = trace_dir / f"{stamp}.jsonl"

    # -- writing ---------------------------------------------------------
    def record(
        self,
        *,
        direction: Direction,
        transport: TransportName,
        payload: dict[str, Any] | None,
        http: dict[str, Any] | None = None,
        kind: str | None = None,
        note: str | None = None,
    ) -> TraceRecord:
        """Build, store and broadcast one trace record. Returns the record."""
        payload = payload or {}
        kind = kind or classify(payload)
        msg_id = payload.get("id")
        method = payload.get("method")
        version = _protocol_version(payload, http)
        if kind == "request" and msg_id is not None:
            self._requests_by_id[(direction, msg_id)] = (method, version)
        elif kind in ("response", "error") and msg_id is not None:
            # A response travels the opposite way to its request and inherits
            # the request's method and protocol version for display.
            request_dir = "server->client" if direction == "client->server" else "client->server"
            method, request_version = self._requests_by_id.pop((request_dir, msg_id), (None, None))
            version = version or request_version

        record: TraceRecord = {
            "seq": 0,
            "ts": utc_timestamp(),
            "direction": direction,
            "transport": transport,
            "kind": kind,
            "method": method,
            "id": msg_id,
            "protocol_version": version,
            "payload": payload or None,
            "http": http,
        }
        if note:
            record["note"] = note
        with self._lock:
            self._seq += 1
            record["seq"] = self._seq
            self._chain.seal(record)
            self._buffer.append(record)
            if self.file_path is not None:
                with self.file_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            listeners = list(self._listeners)
        for listener in listeners:
            listener(record)
        return record

    # -- reading ---------------------------------------------------------
    def snapshot(self, since: int = 0) -> list[TraceRecord]:
        """Records with ``seq > since`` still in the ring buffer, oldest first."""
        with self._lock:
            return [r for r in self._buffer if r["seq"] > since]

    def clear(self) -> None:
        """Empty the ring buffer. The JSONL file on disk is kept as history."""
        with self._lock:
            self._buffer.clear()
            self._requests_by_id.clear()

    def export_jsonl(self) -> str:
        """The current ring buffer as JSON Lines text."""
        return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.snapshot())

    def add_listener(self, listener: Callable[[TraceRecord], None]) -> None:
        """Call ``listener(record)`` for every future record (e.g. a CLI printer)."""
        with self._lock:
            self._listeners.append(listener)

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq


def _protocol_version(payload: dict[str, Any], http: dict[str, Any] | None) -> str | None:
    """Find the protocol version a message declares, header first, then ``_meta``."""
    if http and http.get("mcp_headers", {}).get("MCP-Protocol-Version"):
        return http["mcp_headers"]["MCP-Protocol-Version"]
    params = payload.get("params")
    if isinstance(params, dict):
        meta = params.get("_meta")
        if isinstance(meta, dict) and PROTOCOL_VERSION_META_KEY in meta:
            return str(meta[PROTOCOL_VERSION_META_KEY])
    return None
