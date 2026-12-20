# MCP Workbench: Build Specification (prompt)

A compact, high-level build prompt for an assistant model in an air-gapped coding environment.
Paste the block below as the first message. The model chooses the implementation.
`MCP_Workbench_Handoff.md` in this folder is the detailed reference (exact stages, pins, tests and
full source) to consult when the model needs specifics.

```text
MCP WORKBENCH: BUILD SPECIFICATION

1. PURPOSE
MCP Workbench is a self-contained tool for building, testing and learning MCP servers, clients and
agents. The protocol traffic is the product: every message that crosses the wire is captured and
displayed.

2. SOURCE AND MOTIVATION
Harper, J. "DIA's artificial intelligence chief envisions 'agent-to-agents' interactions that
support military operations." DefenseScoop, 13 August 2026.
https://defensescoop.com/2026/08/13/dia-artificial-intelligence-agent-to-agents/

Maj. Gen. Robert Kinney, Defense Intelligence Agency chief AI officer, speaking at a panel at the
DODIIS Worldwide conference in Tampa, Florida:
- Vision: "Imagine a day where … you're in a combatant command" in which "an agent that is a
  collection management agent is talking to an agent in the 3 [directorate] in operations and
  fires agents potentially, talking to a contested logistics agent in the 4 [directorate],
  talking to another agent in the 6 [directorate for command, control, communications and cyber]
  or the 5 [directorate] in the planning side. That's where this is going."
- Timeline: "building agents and then agents-with-agents is the direction that we want to go."
  The article reports a focus on MCP and agent-to-agent capabilities over the next two to five
  years. Kinney described an MCP "deliverable" as "a more universal way" to access intelligence
  data.
- Guardrails: some mission areas accept more risk and "have a human on the loop versus in the
  loop. But your more irreversible mission areas — you can pick 'em, fires, etc. — you always
  have a human in the loop."
- Trust: "the compliance side, the security side, the zero-trust side," and "how to responsibly be
  able to use agents interacting with agents and not necessarily over-rely on the technology."

This project models that vision in miniature, on MCP, with synthetic data. Section 7 implements
the directorate agents, Section 8 the in-the-loop and on-the-loop guardrails, and slice 4 (Section
10) the zero-trust controls.

3. ENVIRONMENT
- Windows with PowerShell (primary) or Linux. CPython 3.12. VS Code. A PyPI-compatible package
  mirror. No other network access.
- No CDNs, fonts, telemetry or remote assets. Plain HTML/CSS/JavaScript; no build step; no npm.
- Runtime dependency: mcp==2.4.0 only. Reuse what it installs (Starlette, Uvicorn, httpx2, anyio,
  pydantic, cryptography). Justify any additional dependency in the README.
- Pin exact versions in lock files. Verify the mirror before building:
  pip download -r <lockfile> --only-binary=:all:
- Set PYTHONIOENCODING=utf-8. Use pathlib and no shell-specific commands.

4. PROTOCOL AND SDK
Target: MCP specification 2026-07-28 and the official Python SDK mcp==2.4.0 (v2 line). Both may
postdate the model's training data. Read the installed SDK source before using an API. The SDK
builds every protocol message; JSON-RPC is never written by hand.

Facts about this version:
- The protocol is stateless: there is no initialize handshake and no Mcp-Session-Id.
- Streamable HTTP requests carry Mcp-Method and Mcp-Name headers.
- Roots, sampling and protocol logging are deprecated, and server-initiated requests are removed.
  Do not use them: pass paths as tool arguments, call models from the host, and log to stderr.
- MCPServer is imported from mcp.server; Client from mcp.
- A tool returning a pydantic model or dict[str, Any] produces structured output. A bare dict
  does not.
- ToolError produces an error result (isError). ToolAnnotations: read_only_hint,
  destructive_hint, idempotent_hint, open_world_hint.
- Clients send custom _meta with call_tool(..., meta=...). Servers read it through a Context
  parameter (ctx.request_context.meta). Custom keys use the prefix io.github.mcp-workbench/.

5. COMPONENTS
5.1 Server: a glossary tool plus a server_status tool. Both transports, stdio and Streamable HTTP,
    run from the same code. server_status reports process id, start time, uptime and call count,
    showing that one HTTP process serves all callers while stdio starts a new process per
    connection. The stdio server is launched with sys.executable.
5.2 Client and trace recorder: records every message in both directions as JSON Lines, with
    sequence number, timestamp, direction, transport, method, id, payload and, for HTTP, method,
    URL, status and headers. Authorization, Cookie and Proxy-Authorization headers are redacted.
    Command-line client for info, tools and call.
5.3 Web UI: binds to localhost. Connects over either transport, lists and calls tools, shows a
    live trace and exports it. It can start and stop a local HTTP server, because a running server
    occupies its terminal. Rejects foreign Host headers. Renders untrusted text with textContent.
    Keyboard accessible.

6. SAFETY AND CONFIGURATION RULES
- Bind to 127.0.0.1 by default. Print a warning for any other address. No authentication before
  slice 4.
- No secrets, keys or personal data in code, traces, logs or documentation.
- The core workbench runs without the exercise package or the model extras installed. The UI
  imports the exercise lazily and returns 501 for its routes if the package is absent.

7. SYNTHETIC DIRECTORATE EXERCISE
7.1 Agents: J2 intelligence (collection management and all-source fusion), J3 operations and
    fires, J4 contested logistics, J5 plans, J6 C4 and cyber. Each is an MCP server on Streamable
    HTTP and an MCP client of its peers. HTTP is required because several agents must reach the
    same J2 instance and see its state.
7.2 Synthetic data:
    - Fictional countries, a fictional grid and notional units. No real places, units,
      adversaries, systems or frequencies.
    - Generated mission names with an "EX" prefix.
    - The world is generated deterministically from a seed, with no data files.
    - Every record and every tool result carries the marking
      "SYNTHETIC // UNCLASSIFIED // EXERCISE ONLY".
7.3 All-source reporting:
    - Disciplines: HUMINT, SIGINT, GEOINT, MASINT and OSINT.
    - Each report is rated on the Admiralty scale (source reliability A-F, information
      credibility 1-6) and carries its collection time.
    - The world includes: stale imagery; a second-hand report; several OSINT items from one
      origin; a planted influence item; a contradicting report; and a cyber event, known to J6,
      that degrades one collection feed.
7.4 Fusion (J2):
    - Report weight = reliability x credibility x freshness x second-hand penalty x feed health.
    - Echoes count once. Influence items are set aside and listed.
    - Likelihood uses the ICD 203 words.
    - Confidence (low, moderate or high) is based on the number of independent corroborating
      disciplines, the presence of strong fresh reporting, and significant opposing evidence.
    - Each assessment lists what drove it and what would change it. All constants are visible.
7.5 Storyline:
    1. J2 assesses a target with moderate confidence because a feed is degraded.
    2. J2 recommends a sensor retask, executes it and reassesses with high confidence.
    3. J3 gathers estimates from J2, J4 and J5; J4 and J5 query J2 directly.
    4. J3 nominates the target and the run stops for a human decision.
7.6 Traceability: every call carries a correlation id and the caller's role in _meta, and agents
    propagate the id. The traces of all participants join into one chain of hops, rendered as
    swimlanes in the UI and as a text table on the command line.

8. HUMAN CONTROL (enforced by the host)
- Read-only tools run automatically.
- State-changing tools (sensor retask, target nomination) run with the operator notified (human
  on the loop).
- Irreversible tools (the engagement decision) run only after a named person decides (human in
  the loop). The decision and the approver are recorded. If no person is available, nothing
  happens.
- Policy order: the host's policy table first; tool annotations as fallback; an unknown tool that
  is not read-only requires a human.
- Second layer: the irreversible tool itself rejects requests without a matching approval record
  in _meta.
- No real-world effects are simulated. A decision is recorded and nothing else happens.

9. MODEL-DRIVEN MODE (optional)
- Providers, selected by configuration:
  - Anthropic Messages API, using the official anthropic SDK.
  - Any OpenAI-compatible chat-completions endpoint, using the official openai SDK.
  - A scripted provider: offline, the default, and used in tests.
  The SDKs are optional extras with their own lock file.
- Agent tools from tools/list are exposed to the model as ROLE__tool. The model chooses the calls.
  Every call passes through the host approval gate.
- Human-only tools are never offered to the model and are refused if requested. Any nomination
  goes to the same human decision as the scripted run.
- Configuration: environment variables plus command-line flags. The key is read from an
  environment variable named in the configuration; keys never appear in flags, files or traces.
- The model transcript (text, tool calls, stop reasons, refusals, usage) is written beside the
  MCP traces.
- Tests run the real SDKs against a local fake endpoint.
- The model endpoint is the only additional network host.

10. ZERO TRUST
Slice 4a (part of the build):
- An identity for each agent; every call is attributable to its sender. Per-run keys held in
  memory; each agent process receives only its own; requests are signed (standard library HMAC).
- A policy gateway in front of the agents, default deny:
  - authorizes each caller-target-tool combination;
  - reads Mcp-Method and Mcp-Name and rejects requests whose headers disagree with the body;
  - forwards permitted traffic unchanged; refusals are HTTP 403 with a reason, and are logged.
- Agents accept only gateway-forwarded requests, so the gateway cannot be bypassed.
- A probe mode demonstrates refusals: policy, unsigned caller, header mismatch, bypass.
Slice 4b (part of the build):
- Human approvals signed by the host (Ed25519, key pair in memory) and verified by the receiving
  agent, which holds only the public key. The signature covers the approver, the decision, the time,
  the nomination and a hash of the evidence the person was shown; any mismatch is a refusal.
- A hash-chained trace (prev_hash, hash on every record) with a verify command that reports the
  first altered, missing or reordered record. Each run checks every participant's trace.
- No new dependencies; cryptography comes from the existing lock file.

11. QUALITY AND PROCESS
- Teaching-grade code: type hints, docstrings, and comments that explain MCP concepts.
- Tests run offline and cover the server, both transports, the trace recorder, the UI API,
  fusion, the approval policy, the agents end to end, the gateway, signed approvals and the
  trace hash chain.
- On Windows, parent processes close their handles on child processes' log files.
- .venv, caches and traces are excluded from git. Run the tests and check git status before each
  commit.
- Provide PowerShell commands. Each step ends with a verification command and its expected
  output.
- The exercise requires security officer review before use beyond the workbench.

12. DELIVERY
Before writing code, state the architecture and build order, and list open decisions. Then build
in increments, each verified before the next.
```
