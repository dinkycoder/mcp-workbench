"""Process-level facts behind the ``server_status`` tool.

Why this exists
---------------
The same server code runs over stdio and Streamable HTTP, so the tools look
identical. What differs is *who owns the server process and how long it
lives*:

* **stdio**: the client launches the server as a child process. One client per
  process; the process (and everything it remembers) ends when the client
  disconnects. Reconnect and you get a new process.
* **Streamable HTTP**: the server is started on its own and outlives any one
  connection. Every client that reaches the URL talks to the *same* process
  and sees the same in-memory state.

Spec revision 2026-07-28 made the *protocol* stateless (no initialize
handshake, no ``Mcp-Session-Id``). That does not make the *server* stateless:
a process can still keep application data, such as the call counter below.
Over HTTP that data is shared by every client; over stdio it is private to the
one client that launched the process.

Only harmless facts are reported: no user names, environment variables or file
paths, because tool results are sent to the language model.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone

# Plain-language lifecycle per transport, returned with every status so a
# reader (person or model) can interpret the numbers.
LIFECYCLE: dict[str, str] = {
    "stdio": (
        "Launched by this client as a child process. Only this client can reach it, "
        "and it exits when the client disconnects, so every new connection starts a "
        "new process with a new process_id and a call count that starts again at 1."
    ),
    "http": (
        "Started on its own and listening on a URL. It outlives individual "
        "connections and serves every client that reaches the URL, so process_id "
        "stays the same and tool_calls_served keeps rising across connections and "
        "clients."
    ),
    "in-memory": (
        "Running inside the client's own process (used by tests and the smoke "
        "script). No transport boundary at all."
    ),
}


class ProcessStatus:
    """Counts tool calls served by this server process. Thread-safe.

    The SDK may run synchronous tools in worker threads, so the counter is
    guarded by a lock.
    """

    def __init__(self, transport: str) -> None:
        self.transport = transport
        self.process_id = os.getpid()
        self.started_at = datetime.now(timezone.utc)
        self._started_monotonic = time.monotonic()
        self._lock = threading.Lock()
        self._calls = 0

    def count_call(self) -> int:
        """Record one tool call and return the running total."""
        with self._lock:
            self._calls += 1
            return self._calls

    @property
    def uptime_seconds(self) -> float:
        return round(time.monotonic() - self._started_monotonic, 3)

    @property
    def lifecycle(self) -> str:
        return LIFECYCLE.get(self.transport, "Unknown transport.")
