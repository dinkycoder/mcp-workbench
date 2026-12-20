"""``python -m workbench.scenario``: run the synthetic directorate scenario.

Commands::

    python -m workbench.scenario run                # start J2-J6, run the storyline, stop them
    python -m workbench.scenario run --decision reject --approver "Watch officer"
    python -m workbench.scenario run --driver model                     # scripted plan, model loop
    python -m workbench.scenario run --driver model --provider anthropic
    python -m workbench.scenario run --driver model --provider openai \
        --base-url https://llm.example.internal/v1 --model your-model --api-key-env LLM_KEY
    python -m workbench.scenario up                 # start J2-J6 and keep them running (Ctrl+C)
    python -m workbench.scenario serve --role J2    # one agent (used by run/up)
    python -m workbench.scenario world              # print the synthetic world as JSON

While ``up`` is running, point the workbench UI (Streamable HTTP) at any agent,
e.g. http://127.0.0.1:8802/mcp for J2, and call its tools by hand.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import anyio

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH
from workbench.netutil import warn_if_exposed
from workbench.scenario import DEFAULT_SEED, MARKING, ROLES
from workbench.scenario.driver import run_model_vignette
from workbench.scenario.hops import collect_hops, render_hops
from workbench.scenario.llm import DEFAULT_ANTHROPIC_MODEL, PROVIDERS, LLMConfig, LLMConfigError
from workbench.scenario.processes import AgentStartError, agent_url, parse_ports, start_agents, stop_agents
from workbench.scenario.vignette import Host, describe_nomination, run_vignette
from workbench.scenario.world import build_world
from workbench.trace import TraceRecorder

def cmd_serve(args: argparse.Namespace) -> None:
    from workbench.scenario.agents import build_agent

    ports = parse_ports(args.ports)
    urls = {r: agent_url(args.host, p) for r, p in ports.items() if r != args.role}
    recorder = TraceRecorder(trace_dir=Path(args.trace_dir) if args.trace_dir else None)
    server = build_agent(args.role, build_world(args.seed), urls, recorder)
    warn_if_exposed(args.host, f"The {args.role} agent")
    print(f"{args.role} agent ({ROLES[args.role]}): {agent_url(args.host, ports[args.role])}  [{MARKING}]", file=sys.stderr, flush=True)
    server.run(transport="streamable-http", host=args.host, port=ports[args.role], streamable_http_path=DEFAULT_MCP_PATH)


def cmd_up(args: argparse.Namespace) -> None:
    ports = parse_ports(args.ports)
    procs = start_agents(args.host, ports, args.seed, None)
    print(f"Directorate agents running [{MARKING}]:")
    for role, port in ports.items():
        print(f"  {role}  {ROLES[role]:<55} {agent_url(args.host, port)}")
    print("Press Ctrl+C to stop them.")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_agents(procs)


def make_decider(args: argparse.Namespace):
    def decide(nomination: dict) -> tuple[str, str] | None:
        print(describe_nomination(nomination))
        if args.decision:
            print(f"   Decision supplied on the command line: {args.decision} by {args.approver}")
            return args.decision, args.approver
        if not sys.stdin.isatty():
            return None
        answer = input("   Approve or reject? [approve/reject/skip]: ").strip().lower()
        if answer not in ("approve", "reject"):
            return None
        name = input("   Your name or role: ").strip() or "unnamed operator"
        return answer, name
    return decide


def cmd_run(args: argparse.Namespace) -> None:
    ports = parse_ports(args.ports)
    config = None
    if args.driver == "model":
        try:
            config = LLMConfig.from_env(provider=args.provider, model=args.model, base_url=args.base_url,
                                        api_key_env=args.api_key_env, effort=args.effort,
                                        fallbacks=False if args.no_fallbacks else None, max_turns=args.max_turns)
            config.check_sdk()
        except LLMConfigError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Model: {json.dumps(config.describe())}")
        if config.use_fallbacks:
            print("Server-side refusal fallbacks are on (--no-fallbacks turns them off).")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir = (Path(args.trace_root) if args.trace_root else Path.cwd() / "traces" / "scenario") / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    urls = {r: agent_url(args.host, p) for r, p in ports.items()}
    print(f"[{MARKING}]  run directory: {run_dir}")
    procs = start_agents(args.host, ports, args.seed, run_dir)
    try:
        host = Host(urls, run_dir / "HOST", print, make_decider(args))
        if config is None:
            summary = anyio.run(run_vignette, host)
        else:
            summary = anyio.run(run_model_vignette, host, config, run_dir / "MODEL" / "transcript.jsonl")
    finally:
        stop_agents(procs)
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    table = render_hops(hops)
    print(f"\nAgent-to-agent hops for {summary['correlation_id']} ({len(hops)} tools/call messages):")
    print(table)
    summary["approvals"] = host.approvals
    summary["hop_count"] = len(hops)
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (run_dir / "hops.txt").write_text(table + "\n", encoding="utf-8")
    print(f"\nSummary, hops and every agent's trace: {run_dir}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m workbench.scenario", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--host", default=DEFAULT_HOST, help=f"Bind/connect address (default {DEFAULT_HOST}).")
        p.add_argument("--ports", help="Override ports, e.g. J2=9102,J3=9103 (defaults 8802-8806).")
        p.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"World seed (default {DEFAULT_SEED}).")

    run = sub.add_parser("run", help="Start the agents, run the storyline, stop them.")
    common(run)
    run.add_argument("--decision", choices=["approve", "reject"], help="Human decision, for unattended runs.")
    run.add_argument("--approver", default="exercise operator", help="Who made the --decision.")
    run.add_argument("--trace-root", help="Where run directories go (default traces/scenario).")
    model = run.add_argument_group("model-driven runs (slice 3); defaults come from WORKBENCH_LLM_* variables")
    model.add_argument("--driver", choices=["scripted", "model"], default="scripted",
                       help="scripted: the fixed storyline. model: a model chooses the tool calls.")
    model.add_argument("--provider", choices=list(PROVIDERS), help="scripted (offline, default), anthropic or openai.")
    model.add_argument("--model", help=f"Model name (anthropic default {DEFAULT_ANTHROPIC_MODEL}; required for openai).")
    model.add_argument("--base-url", help="Your enterprise endpoint or gateway (the only extra host contacted).")
    model.add_argument("--api-key-env", help="NAME of the environment variable that holds the key (never the key).")
    model.add_argument("--effort", help="Anthropic effort: low, medium (default), high, xhigh, max, or none to omit.")
    model.add_argument("--no-fallbacks", action="store_true", help="Turn off Anthropic server-side refusal fallbacks.")
    model.add_argument("--max-turns", type=int, help="Most model turns before the host stops the loop (default 16).")
    run.set_defaults(func=cmd_run)

    up = sub.add_parser("up", help="Start all agents and keep them running.")
    common(up)
    up.set_defaults(func=cmd_up)

    serve = sub.add_parser("serve", help="Run one directorate agent.")
    common(serve)
    serve.add_argument("--role", choices=list(ROLES), required=True)
    serve.add_argument("--trace-dir", help="Record this agent's outgoing calls here.")
    serve.set_defaults(func=cmd_serve)

    world = sub.add_parser("world", help="Print the synthetic world as JSON.")
    world.add_argument("--seed", type=int, default=DEFAULT_SEED)
    world.set_defaults(func=lambda a: print(json.dumps(build_world(a.seed), indent=2)))

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except AgentStartError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
