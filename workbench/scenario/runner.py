"""Run the scenario in the background for the web UI.

The command line runs the scenario from start to finish and asks for the
human decision with ``input()``. The web UI cannot block like that, so this
runner:

* starts the five directorate agents (in a worker thread, since that waits
  on ports),
* runs the storyline as a background task: scripted, or model-driven
  (slice 3; the model settings come from ``WORKBENCH_LLM_*`` variables in
  the UI's environment, never from the browser),
* pauses at the human-in-the-loop step until the browser sends a decision
  (or the operator chooses to leave the nomination pending),
* exposes a snapshot (status, narrative, live hops, the pending nomination)
  that the browser polls.

The agents stay up after the run finishes, so you can explore them from the
Workbench tab (for example, J2 at http://127.0.0.1:8802/mcp still shows UAS-2
on NAI-04). Stop or a new Start shuts them down.
"""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import anyio.abc

from workbench import DEFAULT_HOST
from workbench.scenario import DEFAULT_GATEWAY_PORT, DEFAULT_PORTS, DEFAULT_SEED, MARKING, ROLES
from workbench.scenario.probes import run_probes
from workbench.scenario.processes import AgentStartError, Launch, launch, stop_agents
from workbench.scenario.driver import run_model_vignette
from workbench.scenario.hops import collect_hops
from workbench.scenario.llm import LLMConfig, LLMConfigError
from workbench.scenario.policy import mode_for
from workbench.scenario.vignette import Choice, Host, run_vignette
from workbench.trace.chain import verify_tree

# idle -> starting -> running -> awaiting_decision -> running -> finished
#                                                  \-> failed / stopped
STATUSES = ("idle", "starting", "running", "awaiting_decision", "finished", "failed", "stopped")


class ScenarioRunner:
    """One scenario run at a time, owned by the UI process."""

    def __init__(self, trace_root: Path | None = None) -> None:
        self.trace_root = trace_root or Path.cwd() / "traces" / "scenario"
        self._procs: list[subprocess.Popen[bytes]] = []
        self._scope: anyio.CancelScope | None = None
        self._reset()

    def _reset(self) -> None:
        """Forget the previous run (its agents must already be stopped)."""
        self.status = "idle"
        self.error: str | None = None
        self.events: list[dict[str, Any]] = []
        self.summary: dict[str, Any] | None = None
        self.pending: dict[str, Any] | None = None
        self.decision: dict[str, Any] | None = None
        self.run_dir: Path | None = None
        self.urls: dict[str, str] = {}
        self.host: Host | None = None
        self.driver = "scripted"
        self.launch: Launch | None = None
        self.probe = False
        self.config: LLMConfig | None = None
        self._decided = anyio.Event()
        self._choice: Choice = None

    # -- browser-facing ----------------------------------------------------
    def snapshot(self, since: int = 0) -> dict[str, Any]:
        return {
            "marking": MARKING,
            "status": self.status,
            "error": self.error,
            "roles": {"HOST": "Operator console (this UI)", **ROLES},
            "urls": self.urls,
            "run_dir": str(self.run_dir) if self.run_dir else None,
            "correlation_id": self.host.correlation_id if self.host else None,
            "events": [e for e in self.events if e["seq"] > since],
            "last_event": self.events[-1]["seq"] if self.events else 0,
            "hops": self.hops(),
            "pending": self.pending,
            "decision": self.decision,
            "summary": self.summary,
            "agents_running": any(p.poll() is None for p in self._procs),
            "gateway": self.launch.gateway_port if self.launch else None,
            # Slice 4b: the fingerprint of the key that signs approvals (public; never the key).
            "approval_key": self.launch.approval_key.fingerprint if self.launch and self.launch.approval_key else None,
            "driver": self.driver,
            "model": model_settings(),
        }

    def hops(self) -> list[dict[str, Any]]:
        if not (self.run_dir and self.host and self.run_dir.exists()):
            return []
        hops = collect_hops(self.run_dir, self.host.correlation_id, {u: r for r, u in self.urls.items()})
        for hop in hops:
            if hop["from"] == "HOST":
                hop["mode"] = self.host.mode_of(hop["to"], hop["tool"])
        return hops

    async def start(self, task_group: anyio.abc.TaskGroup, ports: dict[str, int] | None = None,
                    seed: int = DEFAULT_SEED, host: str = DEFAULT_HOST, driver: str = "scripted",
                    gateway: bool = True, probe: bool = False, gateway_port: int = DEFAULT_GATEWAY_PORT) -> None:
        if self.status in ("starting", "running", "awaiting_decision"):
            raise RuntimeError("A scenario run is already in progress. Stop it first.")
        if driver not in ("scripted", "model"):
            raise ValueError("driver must be scripted or model")
        # Check the model settings before starting anything (raises LLMConfigError).
        config = LLMConfig.from_env() if driver == "model" else None
        if config is not None:
            config.check_sdk()
        await self.stop(final_status="idle")
        ports = {**DEFAULT_PORTS, **(ports or {})}
        self._reset()
        self.driver, self.config, self.probe = driver, config, probe and gateway
        self.status = "starting"
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
        self.run_dir = self.trace_root / stamp
        self.run_dir.mkdir(parents=True, exist_ok=True)
        where = f" behind the gateway on port {gateway_port}" if gateway else ""
        self.say(f"Starting J2-J6 on ports {', '.join(str(ports[r]) for r in ROLES)}{where}...")
        try:
            self.launch = await anyio.to_thread.run_sync(
                launch, host, ports, seed, self.run_dir, gateway_port if gateway else None)
            self._procs = self.launch.procs
            self.urls = self.launch.urls
        except AgentStartError as exc:
            self.status, self.error = "failed", str(exc)
            self.say(f"Could not start the agents: {exc}")
            raise RuntimeError(str(exc)) from exc
        self.host = Host(self.urls, self.run_dir / "HOST", self.say, self._decide, signer=self.launch.host_signer,
                         approval_key=self.launch.approval_key)
        self.status = "running"
        task_group.start_soon(self._run)

    def decide(self, decision: str, approver: str) -> None:
        """Called by the browser: approve, reject or skip (leave pending)."""
        if self.status != "awaiting_decision":
            raise RuntimeError("No nomination is waiting for a decision.")
        if decision == "skip":
            self._choice = None
        elif decision in ("approve", "reject"):
            if len(approver.strip()) < 2:
                raise ValueError("Enter your name or role before deciding.")
            self._choice = (decision, approver.strip())
        else:
            raise ValueError("decision must be approve, reject or skip")
        self._decided.set()

    async def stop(self, final_status: str = "stopped") -> None:
        if self._scope is not None:
            self._scope.cancel()
            self._scope = None
        if self._procs:
            procs, self._procs = self._procs, []
            await anyio.to_thread.run_sync(stop_agents, procs)
            if self.status not in ("finished", "failed"):
                self.status = final_status
            self.pending = None

    # -- internals ---------------------------------------------------------
    def say(self, text: str) -> None:
        self.events.append({"seq": len(self.events) + 1, "text": text})

    async def _decide(self, nomination: dict[str, Any]) -> Choice:
        self.pending = nomination
        self.status = "awaiting_decision"
        await self._decided.wait()
        self.pending = None
        self.status = "running"
        choice = self._choice
        self.decision = (
            {"decision": choice[0], "approver": choice[1]} if choice else {"decision": "left pending", "approver": None}
        )
        return choice

    async def _run(self) -> None:
        assert self.host is not None
        with anyio.CancelScope() as scope:
            self._scope = scope
            try:
                if self.config is None:
                    self.summary = await run_vignette(self.host)
                else:
                    assert self.run_dir is not None
                    self.summary = await run_model_vignette(self.host, self.config,
                                                            self.run_dir / "MODEL" / "transcript.jsonl")
                self.summary["approvals"] = self.host.approvals
                if self.probe and self.launch is not None:
                    self.summary["probes"] = await run_probes(
                        self.urls, self.launch.direct_urls, self.launch.keys, self.host.correlation_id,
                        self.run_dir / "PROBE", self.say, self.run_dir / "GATEWAY" / "decisions.jsonl")
                assert self.run_dir is not None
                self.summary["trace_verification"] = await anyio.to_thread.run_sync(verify_tree, self.run_dir)
                failed = [w for w, r in self.summary["trace_verification"].items() if not r["ok"]]
                self.say("Trace check: every participant's hash chain verifies." if not failed
                         else f"Trace check FAILED for {', '.join(failed)}.")
                self.status = "finished"
                if self.launch is not None and self.launch.gateway_port:
                    self.say("Run finished. The agents are still up behind the gateway. The Workbench tab is an unsigned "
                             "client, so the gateway refuses it (HTTP 403); start without the gateway to call tools "
                             "by hand. Press Stop when done.")
                else:
                    self.say("Run finished. The agents are still up: explore them from the Workbench tab, or press Stop.")
            except Exception as exc:  # noqa: BLE001 - shown in the UI
                self.status, self.error = "failed", f"{type(exc).__name__}: {exc}"
                self.say(f"Run failed: {self.error}")
        if scope.cancelled_caught and self.status not in ("finished", "failed"):
            self.status = "stopped"
            self.say("Run stopped.")


def model_settings() -> dict[str, Any]:
    """The model the UI would use, from its environment. Names only, never a key."""
    try:
        return {"ok": True, **LLMConfig.from_env().describe()}
    except (LLMConfigError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}


def mode_label(mode: str) -> str:
    return {"auto": "auto", "human_on_loop": "human on the loop", "human_in_loop": "human in the loop"}.get(mode, mode)


__all__ = ["STATUSES", "ScenarioRunner", "mode_for", "mode_label"]
