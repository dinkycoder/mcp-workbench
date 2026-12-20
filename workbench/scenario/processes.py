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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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


def gateway_url(base: str, role: str) -> str:
    """An agent's address behind the gateway, e.g. http://127.0.0.1:8800/J2/mcp."""
    return f"{base}/{role}{DEFAULT_MCP_PATH}"


def _spawn(name: str, args: list[str], env: dict[str, str], run_dir: Path | None) -> subprocess.Popen[bytes]:
    if run_dir is None:
        return subprocess.Popen(args, cwd=str(PROJECT_ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # The child inherits its own handle; close ours at once so Windows can
    # later delete or move the run directory.
    with open(run_dir / f"{name}.log", "wb") as log:
        return subprocess.Popen(args, cwd=str(PROJECT_ROOT), env=env, stdout=log, stderr=log)


def start_agents(host: str, ports: dict[str, int], seed: int, run_dir: Path | None, *,
                 gateway_port: int | None = None, keys: dict[str, bytes] | None = None,
                 approval_public_key: str | None = None) -> list[subprocess.Popen[bytes]]:
    """Start one process per directorate (and the gateway, if asked) and wait until all listen.

    With ``gateway_port`` (slice 4a), each agent gets only its own key and the
    gateway's verification key, reaches its peers through the gateway, and
    accepts only gateway-forwarded requests; the gateway gets every key.

    ``approval_public_key`` (slice 4b) goes to J3 only, to verify the host's
    signed human approvals. Without it J3 refuses every decision.
    """
    from workbench.scenario.approval import ENV_APPROVAL_PUBLIC_KEY
    from workbench.scenario.identity import ENV_AGENT_KEY, ENV_ALL_KEYS, ENV_GATEWAY_KEY, GATEWAY, keys_to_env

    listen = dict(ports)
    if gateway_port is not None:
        if keys is None:
            raise ValueError("a gateway needs the participants' keys")
        listen[GATEWAY] = gateway_port
    if len(set(listen.values())) != len(listen):
        raise AgentStartError(f"Each agent and the gateway need their own port: {listen}")
    busy = [f"{r}:{p}" for r, p in listen.items() if port_is_open(host, p)]
    if busy:
        raise AgentStartError(f"Port(s) already in use: {', '.join(busy)}. Stop what is using them or choose other ports.")
    base_env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(PROJECT_ROOT)}
    port_arg = ",".join(f"{r}={p}" for r, p in ports.items())
    procs: list[subprocess.Popen[bytes]] = []
    names: list[str] = []
    for role in ROLES:
        args = [sys.executable, "-m", "workbench.scenario", "serve", "--role", role, "--host", host,
                "--ports", port_arg, "--seed", str(seed)]
        env = dict(base_env)
        if role == "J3" and approval_public_key:
            env[ENV_APPROVAL_PUBLIC_KEY] = approval_public_key
        if gateway_port is not None:
            assert keys is not None
            args += ["--gateway", f"http://{host}:{gateway_port}"]
            env[ENV_AGENT_KEY] = keys[role].hex()
            env[ENV_GATEWAY_KEY] = keys[GATEWAY].hex()
        if run_dir is not None:
            args += ["--trace-dir", str(run_dir / role)]
        procs.append(_spawn(role, args, env, run_dir))
        names.append(role)
    if gateway_port is not None:
        assert keys is not None
        args = [sys.executable, "-m", "workbench.scenario", "gateway", "--host", host, "--port", str(gateway_port),
                "--ports", port_arg]
        if run_dir is not None:
            args += ["--trace-dir", str(run_dir / GATEWAY)]
        procs.append(_spawn(GATEWAY, args, {**base_env, ENV_ALL_KEYS: keys_to_env(keys)}, run_dir))
        names.append(GATEWAY)
    deadline = time.monotonic() + 30
    for name, proc in zip(names, procs):
        while not port_is_open(host, listen[name]):
            if proc.poll() is not None or time.monotonic() > deadline:
                stop_agents(procs)
                raise AgentStartError(f"{name} failed to start on port {listen[name]}; see its log.")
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


@dataclass
class Launch:
    """A running set of agents: processes, the URLs callers should use, and keys.

    ``urls`` go through the gateway when there is one; ``direct_urls`` are the
    agents' own ports. ``keys`` stay in this process's memory only.
    """

    procs: list[subprocess.Popen[bytes]]
    urls: dict[str, str]
    direct_urls: dict[str, str]
    gateway_port: int | None = None
    keys: dict[str, bytes] = field(default_factory=dict, repr=False)
    approval_key: Any = field(default=None, repr=False)  # slice 4b: the host's Ed25519 key

    @property
    def host_signer(self) -> Any:
        from workbench.scenario.identity import Signer

        return Signer("HOST", self.keys["HOST"]) if self.keys else None

    def stop(self) -> None:
        stop_agents(self.procs)


def launch(host: str, ports: dict[str, int], seed: int, run_dir: Path | None,
           gateway_port: int | None = None) -> Launch:
    """Start the agents, behind the gateway if ``gateway_port`` is given (slice 4a).

    Always generates the host's approval key pair (slice 4b) and gives J3 the
    public half; the private half stays in the returned ``Launch``.
    """
    from workbench.scenario.approval import ApprovalKey

    approval = ApprovalKey.generate()
    direct = {r: agent_url(host, p) for r, p in ports.items()}
    if gateway_port is None:
        procs = start_agents(host, ports, seed, run_dir, approval_public_key=approval.public_b64)
        return Launch(procs, direct, direct, approval_key=approval)
    from workbench.scenario.identity import generate_keys

    keys = generate_keys(["HOST", *ROLES])
    procs = start_agents(host, ports, seed, run_dir, gateway_port=gateway_port, keys=keys,
                         approval_public_key=approval.public_b64)
    urls = {r: gateway_url(f"http://{host}:{gateway_port}", r) for r in ports}
    return Launch(procs, urls, direct, gateway_port, keys, approval)
