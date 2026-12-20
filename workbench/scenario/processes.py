"""Start and stop the directorate agent processes.

Each agent is a separate operating-system process serving Streamable HTTP on
its own port, as it would be in a real deployment. Used by the command line
(``python -m workbench.scenario run|up``), the web UI and the tests.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from workbench import DEFAULT_MCP_PATH
from workbench.netutil import port_is_open
from workbench.scenario import DEFAULT_PORTS, ROLES

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def agent_url(host: str, port: int) -> str:
    return f"http://{host}:{port}{DEFAULT_MCP_PATH}"


def parse_ports(text: str | None) -> dict[str, int]:
    """``J2=9102,J3=9103`` -> ports; unspecified roles keep their defaults."""
    ports = dict(DEFAULT_PORTS)
    if text:
        for part in text.split(","):
            role, _, port = part.partition("=")
            ports[role.strip()] = int(port)
    return ports


class AgentStartError(RuntimeError):
    """The directorate agents could not be started."""


def start_agents(host: str, ports: dict[str, int], seed: int, run_dir: Path | None) -> list[subprocess.Popen[bytes]]:
    """Start one process per directorate and wait until all are listening."""
    busy = [f"{r}:{p}" for r, p in ports.items() if port_is_open(host, p)]
    if busy:
        raise AgentStartError(f"Port(s) already in use: {', '.join(busy)}. Stop what is using them or choose other ports.")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(PROJECT_ROOT)}
    port_arg = ",".join(f"{r}={p}" for r, p in ports.items())
    procs = []
    for role in ROLES:
        args = [sys.executable, "-m", "workbench.scenario", "serve", "--role", role, "--host", host,
                "--ports", port_arg, "--seed", str(seed)]
        if run_dir is None:
            procs.append(subprocess.Popen(args, cwd=str(PROJECT_ROOT), env=env,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            continue
        args += ["--trace-dir", str(run_dir / role)]
        # The child inherits its own handle; close ours at once so Windows can
        # later delete or move the run directory.
        with open(run_dir / f"{role}.log", "wb") as log:
            procs.append(subprocess.Popen(args, cwd=str(PROJECT_ROOT), env=env, stdout=log, stderr=log))
    deadline = time.monotonic() + 30
    for role, proc in zip(ROLES, procs):
        while not port_is_open(host, ports[role]):
            if proc.poll() is not None or time.monotonic() > deadline:
                stop_agents(procs)
                raise AgentStartError(f"{role} agent failed to start on port {ports[role]}; see its log.")
            time.sleep(0.1)
    return procs


def stop_agents(procs: list[subprocess.Popen[bytes]]) -> None:
    for proc in procs:
        proc.terminate()
    for proc in procs:
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
