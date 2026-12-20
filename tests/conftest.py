"""Shared pytest fixtures.

Async tests use anyio's pytest plugin (installed with ``mcp``), so no extra
async test plugin is needed: mark a test ``@pytest.mark.anyio``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from workbench.netutil import find_free_port, find_free_ports, port_is_open
from workbench.trace import TraceRecorder

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio (the loop uvicorn and the SDK use by default)."""
    return "asyncio"


@pytest.fixture
def recorder(tmp_path: Path) -> TraceRecorder:
    """A trace recorder that writes its JSONL file into the test's temp dir."""
    return TraceRecorder(trace_dir=tmp_path / "traces")


def start_process(args: list[str], port: int, timeout: float = 20.0) -> subprocess.Popen[bytes]:
    """Start ``python <args>`` and wait until it listens on ``port``."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(PROJECT_ROOT)}
    proc = subprocess.Popen([sys.executable, *args], cwd=str(PROJECT_ROOT), env=env)
    deadline = time.monotonic() + timeout
    while not port_is_open("127.0.0.1", port):
        if proc.poll() is not None:
            raise RuntimeError(f"process exited early with code {proc.returncode}: {args}")
        if time.monotonic() > deadline:
            proc.kill()
            raise TimeoutError(f"nothing listening on port {port} after {timeout}s: {args}")
        time.sleep(0.1)
    return proc


def stop_process(proc: subprocess.Popen[bytes]) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


@pytest.fixture(scope="session")
def http_server_url() -> Iterator[str]:
    """Run the workbench server over Streamable HTTP on a free port."""
    port = find_free_port()
    proc = start_process(["-m", "workbench.server", "--transport", "http", "--port", str(port)], port)
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        stop_process(proc)


@pytest.fixture
def approval_key():  # noqa: ANN201 - ApprovalKey; imported lazily like the scenario package
    """The host's Ed25519 approval key (slice 4b). ``agents`` gives J3 its public half."""
    from workbench.scenario.approval import ApprovalKey

    return ApprovalKey.generate()


@pytest.fixture
def agents(tmp_path: Path, approval_key) -> Iterator[tuple[dict[str, str], Path]]:  # noqa: ANN001
    """The five synthetic directorate agents on free ports, with a run directory.

    J3 trusts ``approval_key``: pass it to ``Host(..., approval_key=...)`` to
    get a decision accepted.
    """
    from workbench.scenario import ROLES
    from workbench.scenario.processes import agent_url, start_agents, stop_agents

    ports = dict(zip(ROLES, find_free_ports(len(ROLES))))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    procs = start_agents("127.0.0.1", ports, 7, run_dir, approval_public_key=approval_key.public_b64)
    try:
        yield {r: agent_url("127.0.0.1", p) for r, p in ports.items()}, run_dir
    finally:
        stop_agents(procs)
