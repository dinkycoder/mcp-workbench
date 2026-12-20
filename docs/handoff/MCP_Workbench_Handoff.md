# MCP Workbench: Rebuild Hand-off (week 1)

This document lets an assistant model inside an air-gapped VS Code rebuild MCP Workbench from scratch,
one short stage at a time. It needs no internet and no access to the original repository: every
file is reproduced in full in Section 8, and Section 7 is the acceptance test suite.

Target: MCP specification revision **2026-07-28**, official MCP Python SDK **mcp==2.4.0** (v2 line), Python **3.12**.

---

## 1. Master prompt (paste this first)

```text
You are helping me rebuild "MCP Workbench", a small teaching tool for the Model Context Protocol (MCP).
I will paste a hand-off document in parts. Follow these rules for the whole session:

1. We work in STAGES. I will paste one stage prompt at a time. Do only that stage. Do not start the next
   stage until I paste it.
2. For each stage, create exactly the files listed, with the content given in the hand-off appendix
   (Section 8). If I paste the appendix text for a file, reproduce it exactly. If you must write a file
   yourself, follow the stage's requirements and the interface contracts (Section 5).
3. Use the MCP Python SDK v2 (package "mcp", version 2.4.0). Its API differs from v1. Use ONLY the imports
   and call patterns in Section 6 ("SDK v2 API notes"). Never use FastMCP, ClientSession.initialize(),
   streamablehttp_client, httpx (use httpx2), McpError, or camelCase Python attributes.
4. Never hand-write JSON-RPC messages. The SDK builds every protocol message.
5. Use pathlib and sys.executable. No shell-specific commands in code. Code must run on Windows and Linux.
6. No network access at run time except the MCP endpoint. No CDNs, web fonts or remote assets.
7. After each stage, tell me the verification command from the stage prompt and what output to expect.
   If my output differs, help me fix it before moving on.
8. Keep explanations short. Show complete files, never "..." placeholders.

Reply "Ready for stage 1" when you have read this.
```

How to use the stages: paste the master prompt, then Stage 1. When its verification passes, paste
Stage 2, and so on. Paste the appendix entry for each file the stage names (or the whole appendix if
your context window allows). Section 7's tests are the acceptance contract: the build is done when
`python -m pytest` reports **100 passed** (or 97 passed and 3 skipped if the optional model SDKs in
`requirements-llm.lock` are not installed).

---

## 2. Environment assumptions

* **OS:** Windows 10/11 with PowerShell (primary), or Linux with bash. No Git Bash needed.
* **Python:** CPython 3.12. On Windows the launcher is `py -3.12`; inside the activated venv use `python`.
* **Encoding:** set `PYTHONIOENCODING=utf-8` before running anything that prints non-ASCII.
* **Network:** a PyPI-compatible package mirror. Nothing else.
* **Editor:** VS Code (any recent version).

Create the project and venv (PowerShell):

```powershell
mkdir C:\path\to\mcp-workbench; cd C:\path\to\mcp-workbench
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"
python --version          # expect: Python 3.12.x
```

Linux: `python3.12 -m venv .venv && source .venv/bin/activate && export PYTHONIOENCODING=utf-8`.

### 2.1 Exact pinned dependencies

Runtime (`requirements.lock`, 28 packages). Only `mcp` is a direct dependency; the rest are its dependencies:

```text
annotated-types==0.8.0
anyio==4.16.0
attrs==26.1.0
cffi==2.1.1
click==8.5.1
cryptography==51.0.1
h11==0.16.0
httpcore2==2.18.1
httpx2==2.18.1
idna==3.22
jsonschema-specifications==2025.9.1
jsonschema==4.26.0
mcp-types==2.4.0
mcp==2.4.0
opentelemetry-api==1.46.2
pycparser==3.12
pydantic==2.14.4
pydantic_core==2.50.5
PyJWT==2.15.1
python-multipart==0.0.37
referencing==0.37.0
rpds-py==2026.9.1
sse-starlette==4.0.1
starlette==1.11.2
truststore==0.10.5
typing-inspection==0.4.5
typing_extensions==4.16.0
uvicorn==0.58.0
```

Development only (`requirements-dev.lock`, adds 11; `colorama` is installed on Windows only):

```text
colorama==0.4.6 ; sys_platform == "win32"
fonttools==4.69.1
fpdf2==2.9.0
iniconfig==2.3.1
lxml==6.2.1
packaging==26.4
pillow==13.0.0
pluggy==1.7.0
Pygments==2.21.0
pytest==9.2.0
python-docx==1.2.0
```

Optional, for model-driven scenario runs only (`requirements-llm.lock`, adds 5). Install it only if your
enterprise model endpoint is reachable and you want a model to drive the scenario; everything else, and the
offline `scripted` provider, works without it:

```text
anthropic==2.23.0
docstring_parser==0.18.0
jiter==0.21.0
openai==3.74.1
sniffio==1.3.1
```

### 2.2 Verify the mirror carries every pin

Run these after creating `requirements.lock` and `requirements-dev.lock` (Stage 1):

```powershell
# 1. Download only: proves every pinned wheel exists on the mirror for this platform.
python -m pip download -r requirements-dev.lock --only-binary=:all: -d $env:TEMP\mcp-wheels
# expect: "Successfully downloaded ..." listing 39 packages on Windows (38 on Linux), no errors

# 2. Install and check consistency.
python -m pip install -r requirements-dev.lock
python -m pip check
# expect: No broken requirements found.

# 3. Confirm the SDK version.
python -c "import importlib.metadata as m; print(m.version('mcp'), m.version('httpx2'), m.version('starlette'))"
# expect: 2.4.0 2.18.1 1.11.2
```

If a single package is missing, `pip download` names it; ask the mirror administrators for that exact version.
For the optional model SDKs, repeat step 1 with `requirements-llm.lock` (expect 33 packages).

---

## 3. File tree

```text
mcp-workbench/
  .gitignore
  pyproject.toml
  requirements.lock
  requirements-dev.lock
  requirements-llm.lock          optional: model SDKs for model-driven scenario runs
  README.md                      (optional for the rebuild)
  workbench/
    __init__.py                  constants: PROTOCOL_VERSION, default host/ports
    __main__.py                  python -m workbench  -> UI
    netutil.py                   loopback check, warning, free port, port probe
    server/
      __init__.py
      __main__.py                python -m workbench.server --transport stdio|http
      app.py                     MCPServer with define_mcp_term and server_status
      glossary.py                glossary loading, lookup, suggestions
      glossary.json              27 MCP terms
      status.py                  ProcessStatus: per-process facts for server_status
    client/
      __init__.py
      __main__.py                python -m workbench.client (CLI)
      connection.py              connect(), LiveConnection
    trace/
      __init__.py
      __main__.py                python -m workbench.trace verify (slice 4b)
      recorder.py                TraceRecorder: ring buffer + JSONL
      chain.py                   prev_hash/hash chain and its verifier (slice 4b)
      transport.py               wiretap, httpx2 hooks, traced_stdio/traced_http
    scenario/
      __init__.py                MARKING, roles, ports, _meta keys
      world.py                   seeded synthetic all-source world
      fusion.py                  ratings -> likelihood and confidence
      agents.py                  J2-J6 MCP servers that call each other
      policy.py                  host approval policy (in / on the loop)
      vignette.py                scripted host storyline
      hops.py                    join agent traces into one chain
      processes.py               start/stop the agent processes
      llm.py                     model adapters: scripted, Anthropic, OpenAI-compatible
      driver.py                  model-driven run through the same host gate
      identity.py                per-participant keys, request signing, agent-side check
      acl.py                     default-deny access policy (caller, target, tool)
      gateway.py                 policy gateway on port 8800
      probes.py                  four calls the gateway or agents must refuse
      approval.py                Ed25519-signed human approvals (slice 4b)
      runner.py                  background run + decision wait for the UI
      __main__.py                python -m workbench.scenario run|up|serve|world
    ui/
      __init__.py
      app.py                     Starlette app + JSON API
      static/
        index.html
        style.css
        app.js
  scripts/
    smoke_inmemory.py            in-process smoke test of the server
    build_handoff.py             renders this document (not needed for the rebuild)
  tests/
    __init__.py
    conftest.py
    e2e_helpers.py
    test_glossary.py
    test_e2e_stdio.py
    test_e2e_http.py
    test_trace.py
    test_server_status.py
    test_scenario.py
    fake_llm.py                  local stand-in for a model endpoint (tests only)
    test_llm.py
    test_gateway.py
    test_approval_trace.py
    test_ui.py
  traces/                        created at run time, gitignored
```

---

## 4. Build stages

Each stage is a standalone prompt. Paste it, plus the appendix text of the files it names.

### Stage 1: Project scaffold

```text
STAGE 1 - Project scaffold.
Goal: an installable Python package "mcp-workbench" (import name "workbench") with exact pins.
Create these files exactly as in the appendix:
  .gitignore, pyproject.toml, requirements.lock, requirements-dev.lock,
  workbench/__init__.py, workbench/netutil.py
Requirements:
- pyproject: setuptools build, requires-python >=3.12, the only runtime dependency is "mcp==2.4.0";
  dev extra = pytest==9.2.0, python-docx==1.2.0, fpdf2==2.9.0; package data for *.json and ui static files;
  pytest testpaths = ["tests"].
- workbench/__init__.py defines __version__ = "0.1.0", PROTOCOL_VERSION = "2026-07-28",
  DEFAULT_HOST = "127.0.0.1", DEFAULT_SERVER_PORT = 8765, DEFAULT_UI_PORT = 8700, DEFAULT_MCP_PATH = "/mcp".
- netutil.py: is_loopback(host), warn_if_exposed(host, what) (prints to STDERR only),
  find_free_port(host), port_is_open(host, port, timeout).
Then install:
  python -m pip install -r requirements-dev.lock
  python -m pip install -e . --no-deps
```

Verify:

```powershell
python -c "import workbench, importlib.metadata as m; print(workbench.PROTOCOL_VERSION, m.version('mcp'))"
```

Expected output: `2026-07-28 2.4.0`

### Stage 2: Glossary (no MCP yet)

```text
STAGE 2 - Glossary data and lookup.
Goal: plain-Python glossary logic, unit tested, with no MCP imports.
Create exactly as in the appendix:
  workbench/server/glossary.json, workbench/server/glossary.py,
  tests/__init__.py (empty), tests/test_glossary.py
Requirements:
- glossary.json follows the schema in Section 5.3: 27 terms, spec_revision "2026-07-28".
- normalize(text): strip spaces and quotes/backticks, lowercase, treat runs of spaces, hyphens and
  underscores as one space.
- Glossary.lookup(term) returns a GlossaryEntry or raises UnknownTermError(term, suggestions) whose message
  is "Unknown MCP term '<term>'. Did you mean: '<a>', '<b>', '<c>'?" (or a hint if there are no suggestions).
- Glossary.suggest(term, limit=3): difflib close matches first, then substring matches, de-duplicated.
- default_glossary() loads the packaged JSON once (functools.lru_cache).
Do not create tests/conftest.py yet.
```

Verify:

```powershell
python -c "from workbench.server.glossary import default_glossary as g; x=g(); print(len(x.entries), x.lookup('streamable-http').term, x.suggest('tool/cal'))"
python -m pytest tests/test_glossary.py -q
```

Expected output: `27 Streamable HTTP ['tools/call', 'tools/list', 'Tool']`, then `34 passed`.

### Stage 3: MCP server

```text
STAGE 3 - The MCP server.
Goal: one MCPServer exposing the tools define_mcp_term and server_status over stdio or Streamable HTTP,
selected by a CLI flag.
Create exactly as in the appendix:
  workbench/server/__init__.py, workbench/server/status.py, workbench/server/app.py,
  workbench/server/__main__.py, scripts/smoke_inmemory.py
Requirements:
- app.build_server(transport="in-memory") returns MCPServer("mcp-workbench-glossary", title=..., version=__version__,
  instructions=..., log_level="WARNING").
- The tool is registered with @mcp.tool(title="Define an MCP term", description=TOOL_DESCRIPTION,
  annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)).
  Its one parameter is term: Annotated[str, Field(description=..., min_length=1, max_length=100,
  examples=["tools/call", "Streamable HTTP", "_meta"])].
- It returns a pydantic model TermDefinition(term, category, definition, spec_reference, see_also),
  so the SDK generates outputSchema and structuredContent.
- An unknown term raises ToolError(str(UnknownTermError)) so the model sees isError: true and suggestions.
- server_status takes no arguments and returns ServerStatus(transport, process_id, started_at,
  uptime_seconds, tool_calls_served, lifecycle) from one ProcessStatus per process. Every tool call
  increments its thread-safe counter. It must never return user names, environment variables or paths.
- __main__.py passes build_server(transport=args.transport) so server_status reports the real transport.
- __main__.py: argparse flags --transport stdio|http (default stdio), --host 127.0.0.1, --port 8765,
  --path /mcp. stdio -> server.run(transport="stdio"). http -> warn_if_exposed(host), print the URL to
  STDERR, then server.run(transport="streamable-http", host=..., port=..., streamable_http_path=...).
  NEVER print to stdout (on stdio, stdout is the protocol channel).
```

Verify:

```powershell
python scripts/smoke_inmemory.py
```

Expected output:

```text
protocol version: 2026-07-28
tools: ['define_mcp_term', 'server_status']
stdio -> transport
tool/cal -> isError: True
```

Optional: `python -m workbench.server --transport http` prints
`MCP Workbench server: Streamable HTTP on http://127.0.0.1:8765/mcp` and keeps running (Ctrl+C to stop).

### Stage 4: Trace recorder and wiretap

```text
STAGE 4 - Protocol tracing.
Goal: record every MCP message in both directions without modifying the SDK.
Create exactly as in the appendix:
  workbench/trace/__init__.py, workbench/trace/recorder.py, workbench/trace/chain.py,
  workbench/trace/__main__.py, workbench/trace/transport.py
Requirements:
- recorder.TraceRecorder(capacity=2000, trace_dir=Path.cwd()/"traces"): thread-safe deque ring buffer,
  appends each record as one JSON line to traces/<UTC timestamp>.jsonl (trace_dir=None disables the file),
  record(...) builds the record schema in Section 5.4, snapshot(since), clear(), export_jsonl(),
  add_listener(fn), last_seq. classify(): request / notification / response / error.
  A response inherits method and protocol_version from the request with the same id.
- chain.py (tamper evidence): every record gains prev_hash (64 zeros for the first) and hash = SHA-256
  of the record's canonical JSON (sorted keys, no whitespace, every field except hash). verify_lines()
  reports the first seq that fails and why: edited, removed or reordered. ChainedLog is an append-only
  chained JSONL file for writers other than TraceRecorder. "python -m workbench.trace verify PATH..."
  checks files or directories; exit 0 when all verify.
- transport.wiretap(inner, recorder, transport_name, record_outgoing=True, http_correlator=None):
  async context manager that enters the SDK transport, creates two zero-capacity anyio memory streams,
  runs two pump tasks (client->server and server->client) that record and forward SessionMessage objects,
  and yields (read_stream, write_stream) to the Client.
- HttpCorrelator: httpx2 event hooks. on_request records the outgoing JSON body with headers;
  on_response stores status + headers by JSON-RPC id for the read pump, or records an "http-ack" for
  notifications. Redact Authorization, Cookie and Proxy-Authorization values.
- stdio_server_parameters(): StdioServerParameters(command=sys.executable,
  args=["-m","workbench.server","--transport","stdio"], env={"PYTHONIOENCODING":"utf-8",
  "PYTHONPATH": <project root>}, cwd=<project root>).
- traced_stdio(recorder) and traced_http(recorder, url) return transports for mcp.Client.
  traced_http builds httpx2.AsyncClient(timeout=httpx2.Timeout(30.0, read=300.0), event_hooks=...)
  and passes it to streamable_http_client(url, http_client=...).
```

Verify:

```powershell
python -c "from workbench.trace.recorder import TraceRecorder as T; r=T(trace_dir=None); print(r.record(direction='client->server', transport='stdio', payload={'jsonrpc':'2.0','id':1,'method':'tools/list'})['kind'], r.record(direction='server->client', transport='stdio', payload={'jsonrpc':'2.0','id':1,'result':{}})['method'])"
```

Expected output: `request tools/list`

### Stage 5: MCP client and CLI

```text
STAGE 5 - The MCP client.
Goal: connect over either transport with mcp.Client through the wiretap, list tools, call a tool,
report the negotiated protocol version.
Create exactly as in the appendix:
  workbench/client/__init__.py, workbench/client/connection.py, workbench/client/__main__.py
Requirements:
- connection.connect(transport, recorder, url=None, stdio_params=None, read_timeout_seconds=30.0):
  async context manager yielding a connected Client(target, client_info=CLIENT_INFO,
  read_timeout_seconds=...). CLIENT_INFO = Implementation(name="mcp-workbench-client", version=__version__).
- LiveConnection: a dataclass whose background task owns "async with connect(...)" (anyio cancel scopes
  must be entered and exited in the same task) and waits on an anyio.Event until close() is called.
- result_to_dict / tool_to_dict: model_dump(by_alias=True, mode="json", exclude_none=True).
- CLI: python -m workbench.client [--transport stdio|http] [--url URL] [--trace] [--no-trace-file]
  {info | tools | call NAME [JSON] [--term TERM]}. Prints "Connected over <t>. Negotiated protocol
  version: <v>". With --trace, prints each record to STDERR. Exit code 2 if the tool result isError.
```

Verify (stdio; the client launches the server itself):

```powershell
python -m workbench.client --no-trace-file --transport stdio call define_mcp_term --term host
```

Expected output starts with:

```text
Connected over stdio. Negotiated protocol version: 2026-07-28
Server: mcp-workbench-glossary 0.1.0
{
  "_meta": {
```

and the JSON contains `"isError": false` and `"term": "Host"`. With `--trace`, stderr shows:

```text
[  1] --> stdio request      server/discover id=1
[  2] <-- stdio response     server/discover id=1
[  3] --> stdio request      tools/call id=2
[  4] <-- stdio response     tools/call id=2
[  5] --> stdio request      tools/list id=3
[  6] <-- stdio response     tools/list id=3
```

(`tools/list` after `tools/call` is the SDK fetching the outputSchema to validate structuredContent.)

Verify HTTP: in terminal A run `python -m workbench.server --transport http`; in terminal B run
`python -m workbench.client --no-trace-file --transport http --url http://127.0.0.1:8765/mcp --trace call define_mcp_term --term Mcp-Name`.
Expected stderr includes
`headers: MCP-Protocol-Version: 2026-07-28 Mcp-Method: tools/call Mcp-Name: define_mcp_term` and `HTTP 200`.

### Stage 6: Web UI

```text
STAGE 6 - The web UI (a small MCP host).
Goal: python -m workbench serves a one-page UI at http://127.0.0.1:8700 with a transport toggle,
Connect, a tool panel and a live trace pane.
Create exactly as in the appendix:
  workbench/__main__.py, workbench/ui/__init__.py, workbench/ui/app.py,
  workbench/ui/static/index.html, workbench/ui/static/style.css, workbench/ui/static/app.js
Requirements:
- Starlette app (build_app) with the JSON API in Section 5.2; a lifespan task group owns LiveConnection.
- LocalServer starts "sys.executable -m workbench.server --transport http --host 127.0.0.1 --port N"
  as a subprocess, waits until the port accepts connections, and is terminated on shutdown.
- POST endpoints require Content-Type: application/json (CSRF guard). TrustedHostMiddleware allows only
  127.0.0.1 and localhost when bound to loopback.
- Frontend: plain HTML/CSS/JS, no external assets, textContent only (no innerHTML), <details> elements
  for trace entries (keyboard accessible), badges for Mcp-Method and Mcp-Name, Clear and Export trace,
  polls GET /api/trace?since=N every 400 ms. Argument editor pre-filled from inputSchema
  (default, then examples[0], then an empty value by type). Ctrl+Enter runs the tool.
- main(): --host (default 127.0.0.1), --port (default 8700), --no-browser; warns if not loopback;
  opens the local browser with webbrowser.open unless --no-browser; uvicorn.run(app, ...).
```

Verify: terminal A `python -m workbench --no-browser` prints `MCP Workbench UI: http://127.0.0.1:8700/`.
Terminal B:

```powershell
Invoke-RestMethod -Method Post -ContentType application/json -Body '{"transport":"stdio"}' http://127.0.0.1:8700/api/connect | Select-Object connected, protocol_version
```

Expected output: `connected` True, `protocol_version` 2026-07-28. Then open http://127.0.0.1:8700 in a browser,
choose Streamable HTTP, press *Start local HTTP server*, *Connect*, *Run*: the trace shows six entries with
`Mcp-Method` and `Mcp-Name` badges.

### Stage 7: Acceptance tests

```text
STAGE 7 - Core test suite.
Goal: the acceptance suite in Section 7 passes.
Create exactly as in Section 7 / the appendix:
  tests/conftest.py, tests/e2e_helpers.py, tests/test_e2e_stdio.py, tests/test_e2e_http.py,
  tests/test_trace.py, tests/test_server_status.py, tests/test_ui.py
  (tests/__init__.py and tests/test_glossary.py exist from Stage 2)
Async tests use anyio's pytest plugin (installed with mcp) via @pytest.mark.anyio and an
anyio_backend fixture returning "asyncio". Do NOT install pytest-asyncio.
Run: python -m pytest
If a test fails, fix the application code, not the test.
```

Expected output ends with: `52 passed in N.NNs`

### Stage 8: Synthetic directorate scenario (agents talking to agents)

```text
STAGE 8 - Synthetic J2-J6 directorate agents over MCP.
Goal: five MCP servers (J2 intelligence, J3 operations and fires, J4 contested logistics, J5 plans,
J6 C4 and cyber) that call each other over Streamable HTTP, a host storyline that is either scripted
or chosen by a model through the same approval gate, and a human in the loop for the irreversible
step. Everything synthetic and marked.
Create exactly as in the appendix:
  workbench/scenario/__init__.py, world.py, fusion.py, agents.py, policy.py, vignette.py, hops.py,
  processes.py, llm.py, driver.py, identity.py, acl.py, gateway.py, probes.py, approval.py, runner.py,
  __main__.py, requirements-llm.lock, and tests/test_scenario.py, tests/fake_llm.py, tests/test_llm.py,
  tests/test_gateway.py, tests/test_approval_trace.py
  (workbench/ui/app.py and static/ already contain the Scenario tab from Stage 6: the UI imports the
  scenario package lazily, so until this stage its /api/scenario routes answer 501.)
Requirements:
- MARKING = "SYNTHETIC // UNCLASSIFIED // EXERCISE ONLY" on every report and every tool result.
- world.build_world(seed) is deterministic and returns a deep copy. Fictional theater (Blueland, Redland,
  Grayland), fictional grid, mission names always prefixed "EX". All five disciplines (HUMINT, SIGINT,
  GEOINT, MASINT, OSINT) with Admiralty ratings (reliability A-F, credibility 1-6).
- fusion.fuse(): weight = reliability x credibility x freshness x second-hand x feed health; echoes
  (same origin_id) count once; reports with influence indicators are set aside; ICD 203 likelihood
  words; confidence from independent disciplines on the favoured side, strong fresh reporting and
  significant opposing evidence.
- Every tool returns StaffProduct(marking, agent, product, correlation_id, data).
- Agents call peers with Client.call_tool(..., meta={correlationId, callerAgent}) under the
  "io.github.mcp-workbench/" prefix and read it from ctx.request_context.meta.
- policy.mode_for(): host policy first; annotations only as fallback; unknown non-read-only tools
  need a human. J3.decide_engagement refuses without a matching humanApproval record in _meta.
- llm.py: one ModelSession interface (step, add_tool_results) with three providers: scripted (default,
  offline), anthropic (official anthropic SDK, Messages API, default model claude-opus-5-5, tool_choice
  left at auto, assistant content passed back unchanged, stop_reason "refusal" checked first, server-side
  fallbacks on unless a base_url is set) and openai (official openai SDK, chat completions, any
  OpenAI-compatible base_url). The SDKs are OPTIONAL extras imported only when that provider is used.
  LLMConfig reads WORKBENCH_LLM_* and flags; it holds the NAME of the key variable, never a key.
- driver.py: MCP tools/list -> model tools named ROLE__tool; tools the host reserves for a human
  (decide_engagement) are never offered and are refused if named; every call goes through Host.call;
  the model side is written to MODEL/transcript.jsonl; any nomination goes to the same human decision.
- Zero trust (slice 4a, on by default; --no-gateway turns it off): identity.py generates a key per
  participant (HOST, J2-J6, GATEWAY) in memory; each agent gets only its own key and the gateway's via its
  environment. Every request is HMAC-SHA256 signed over caller, timestamp, HTTP method, path, Mcp-Method,
  Mcp-Name and the body's SHA-256 (an httpx2 request hook passed through connect(..., signer=)).
  gateway.py (Starlette, port 8800, /<ROLE>/mcp) verifies the signature, checks Mcp-Method/Mcp-Name
  against the body and _meta callerAgent against the signer, applies acl.py (default deny), then forwards
  unchanged with a countersignature and streams the reply back. Agents (RequireGateway middleware around
  MCPServer.streamable_http_app) refuse anything not countersigned. Refusals are HTTP 403 + JSON reason,
  logged to GATEWAY/decisions.jsonl and merged into the hops. Keys never written; signatures redacted.
- Signed approvals and tamper-evident traces (slice 4b, always on): launch() generates an Ed25519 key
  pair (cryptography package, already installed by mcp) in memory and gives J3 only the public key
  (WORKBENCH_APPROVAL_PUBLIC_KEY). The host signs the humanApproval record (approver, decision,
  decided_at, nomination_id, evidence_sha256 = SHA-256 of the canonical JSON of the evidence shown).
  J3.decide_engagement verifies the signature, the key fingerprint, every field against the arguments
  and the evidence hash against the nomination it holds; it refuses otherwise. J3's decision record and
  summary.json keep algorithm, key_fingerprint, signature and evidence_sha256, never the private key.
  GATEWAY/decisions.jsonl and MODEL/transcript.jsonl are hash-chained like traces. At the end of a run,
  chain.verify_tree(run_dir) gives a per-participant result, stored as summary["trace_verification"]
  and shown in the Scenario tab's Integrity checks panel.
- runner.ScenarioRunner runs the storyline (driver "scripted" or "model") in the UI's task group, pauses at the human-in-the-loop step
  until POST /api/scenario/decide, keeps the agents up afterwards, and stops them on Stop or UI exit.
- NEVER real places, units, adversaries, systems or frequencies.
```

Verify:

```powershell
python -m workbench.scenario run --decision approve --approver "exercise operator"
```

Then the model loop, offline (the scripted provider plays the storyline through it; no key, no network):

```powershell
python -m workbench.scenario run --driver model --decision approve --approver "exercise operator"
```

It prints `16 tools offered; withheld for a human: J3__decide_engagement`, the same 22 hops, and writes
`MODEL/transcript.jsonl` in the run directory. With an enterprise endpoint and `requirements-llm.lock`
installed, add for example `--provider openai --base-url https://<your-endpoint>/v1 --model <name>
--api-key-env <VARIABLE_NAME>`.

Then the gateway probes:

```powershell
python -m workbench.scenario run --probe --decision approve --approver "exercise operator"
```

It ends with four `REFUSED` probe lines (policy, unsigned, header mismatch, gateway bypass) and a hop table
of 22 calls plus 2 marked `[refused by the gateway: ...]`. With `--no-gateway` the original 22 hops run on
the agents' own ports. Every run now ends with a trace check: one `verified, N records in 1 file(s)` line
per participant (GATEWAY, HOST, J2-J5, PROBE; J6 makes no outgoing calls), and step 7 prints
`Approval signed with the operator console's key ed25519:<16 hex>` before `N-1 APPROVED ... J3 verified the
signature`. Check a run directory again at any time (change one character in a J2 trace line first to see
`FAILED at seq N: edited`):

```powershell
python -m workbench.trace verify traces\scenario\<run directory>
```

Then run `python -m pytest`: it ends with `100 passed in N.NNs` (97 passed, 3 skipped without the optional
model SDKs).

Expected scenario output (abridged): H-1 goes from `likely (p=0.74), moderate confidence` to `very likely (p=0.88), high
confidence`; J4 reports convoy risk HIGH on BLUE-2; J5 reports DP-2 met; `N-1 APPROVED by exercise operator`;
then a table of 22 agent-to-agent hops. Without `--decision` and with no keyboard input, the nomination
stays PENDING and only 21 hops occur.

### Next

Stages 1-8 rebuild everything built so far, including slices 4a (identity and the gateway) and 4b (signed
approvals and tamper-evident traces). The next work is the README roadmap, starting with Week 2 (VS Code as
a second client). These are teaching controls in a synthetic exercise, not accredited security. Have your
security officer review any use beyond that.

---

## 5. Interface contracts

### 5.1 Command lines and ports

| Command | Flags | Defaults |
|---|---|---|
| `python -m workbench.server` | `--transport stdio\|http`, `--host`, `--port`, `--path` | `stdio`, `127.0.0.1`, `8765`, `/mcp` |
| `python -m workbench.client` | `--transport stdio\|http`, `--url`, `--trace`, `--no-trace-file`; subcommands `info`, `tools`, `call NAME [JSON] [--term T]` | `stdio`, `http://127.0.0.1:8765/mcp` |
| `python -m workbench` | `--host`, `--port`, `--no-browser` | `127.0.0.1`, `8700` |
| `python -m workbench.trace` | `verify PATH...` (files or directories of `.jsonl`) | exit 0 when every file verifies, 1 otherwise |
| `python -m workbench.scenario` | subcommands `run` (`--decision approve\|reject`, `--approver`, `--trace-root`; model runs: `--driver scripted\|model`, `--provider scripted\|anthropic\|openai`, `--model`, `--base-url`, `--api-key-env NAME`, `--effort`, `--no-fallbacks`, `--max-turns`; zero trust: `--probe`, `--gateway-port`, `--no-gateway`), `up` (`--gateway-port`, `--no-gateway`), `gateway --port [--trace-dir]` (used by run/up), `serve --role J2..J6 [--trace-dir]`, `world`; all take `--host`, `--ports J2=N,...`, `--seed` | `127.0.0.1`; J2-J6 on `8802`-`8806` at `/mcp`; gateway `8800` at `/<ROLE>/mcp`; seed `7` |

Binding to anything but loopback prints a multi-line `WARNING` to stderr (no authentication in week 1).

### 5.2 UI JSON API (http://127.0.0.1:8700)

| Method + path | Body | Returns |
|---|---|---|
| `GET /` | | the page |
| `GET /api/status` | | `{connected, transport, url, protocol_version, target_protocol_version, server_info, instructions, error, local_server:{running,url}, trace_file}` |
| `POST /api/connect` | `{"transport":"stdio"\|"http","url":"..."}` | status + `tools` (wire-format Tool objects); 502 with `{"error"}` on failure |
| `POST /api/disconnect` | `{}` | status |
| `GET /api/tools` | | `{"tools":[...]}`; 409 if not connected |
| `POST /api/call` | `{"name":"define_mcp_term","arguments":{"term":"host"}}` | `{"result": CallToolResult (camelCase)}`; 502 on JSON-RPC error |
| `GET /api/trace?since=N` | | `{"records":[...], "last_seq":N}` |
| `POST /api/trace/clear` | `{}` | `{"cleared":true,"last_seq":N}` |
| `GET /api/trace/export` | | JSON Lines download `mcp-trace.jsonl` |
| `POST /api/server/start` | `{"port":8765}` | status + `url`; 409 if the port is busy |
| `POST /api/server/stop` | `{}` | status |
| `GET /api/scenario?since=N` | | `{marking, status, error, roles, urls, run_dir, correlation_id, events (seq > N), last_event, hops, pending, decision, summary, agents_running, driver, model, gateway, approval_key}` (`gateway` = port or null; `approval_key` = the Ed25519 key fingerprint, never the key; `summary` carries `decision.approval` and `trace_verification`; hops carry `refused` and `reason`) (`model` = the WORKBENCH_LLM_* settings, names only, or `{ok:false,error}`); 501 if the scenario package is absent |
| `POST /api/scenario/start` | `{"ports":{"J2":8802,...}, "driver":"scripted"\|"model", "gateway":true, "probe":false}` (all optional) | snapshot; 400 for a bad driver, flag or model setting; 409 if a run is in progress or a port is busy |
| `POST /api/scenario/decide` | `{"decision":"approve"\|"reject"\|"skip","approver":"..."}` | snapshot; 400 without an approver for approve/reject; 409 if nothing is pending |
| `POST /api/scenario/stop` | `{}` | snapshot; stops the run and the agents |

POSTs without `Content-Type: application/json` get 400. Requests with a foreign `Host` header get 400.

### 5.3 Glossary JSON schema (`workbench/server/glossary.json`)

```json
{
  "schema_version": 1,
  "spec_revision": "2026-07-28",
  "terms": [
    {
      "term": "tools/call",
      "aliases": ["call tool", "tools call"],
      "category": "method",
      "definition": "Plain-language definition, at least 40 characters.",
      "spec_section": "server/tools",
      "see_also": ["Tool", "tools/list", "structuredContent", "isError"]
    }
  ]
}
```

`category` is one of `architecture`, `primitive`, `transport`, `protocol`, `method`, `field`, `header`.
Every `see_also` entry must itself be a term or alias. No spelling (after `normalize`) may map to two terms.
The 27 terms: Host, Client, Server, Tool, Resource, Prompt, Transport, stdio, Streamable HTTP, JSON-RPC,
tools/list, tools/call, inputSchema, outputSchema, structuredContent, isError, MCP-Protocol-Version,
Mcp-Method, Mcp-Name, _meta, resultType, Stateless core, server/discover, Capabilities, Protocol version,
Notification, Multi round-trip request.

Tool result (`structuredContent`) of `define_mcp_term`:

```json
{"term": "Host", "category": "architecture", "definition": "...",
 "spec_reference": "MCP specification 2026-07-28, architecture", "see_also": ["Client", "Server"]}
```

### 5.4 Trace record schema

One JSON object per message (in the ring buffer, the export, and each line of `traces/<timestamp>.jsonl`):

| Field | Type | Meaning |
|---|---|---|
| `seq` | int | 1, 2, 3 ... per recorder |
| `ts` | string | UTC, `YYYY-MM-DDTHH:MM:SS.mmmZ` |
| `direction` | string | `client->server` or `server->client` |
| `transport` | string | `stdio` or `http` |
| `kind` | string | `request`, `response`, `error`, `notification`, `http-ack`, `transport-error` |
| `method` | string or null | JSON-RPC method; for responses, the method of the matching request |
| `id` | int, string or null | JSON-RPC id (null for notifications) |
| `protocol_version` | string or null | from `MCP-Protocol-Version` header, else `_meta["io.modelcontextprotocol/protocolVersion"]`, else inherited from the request |
| `payload` | object or null | the full JSON-RPC message, camelCase as on the wire |
| `http` | object or null | null on stdio; else `{method, url, status, request_headers, response_headers, mcp_headers}` |
| `note` | string (optional) | explanation for `http-ack` and `transport-error` records |
| `prev_hash` | string | slice 4b: the previous record's `hash`; 64 zeros for the first record |
| `hash` | string | slice 4b: SHA-256 (hex) of this record's canonical JSON (sorted keys, no whitespace), all fields except `hash` |

`mcp_headers` holds `MCP-Protocol-Version`, `Mcp-Method`, `Mcp-Name` (when present) and any `Mcp-Param-*`.
Outgoing HTTP records have `status: null` and `response_headers: null`; the matching response record has both.

---

## 6. SDK v2 API notes (mcp==2.4.0)

The enclave model may only know SDK v1. These are the exact imports and patterns this build uses.

### 6.1 Imports used

```python
from mcp import Client, StdioServerParameters, stdio_client, MCPError
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.message import SessionMessage
from mcp.types import CallToolResult, Implementation, TextContent, Tool, ToolAnnotations
import httpx2      # the SDK's HTTP client (NOT httpx)
import anyio
```

### 6.2 v1 to v2 changes that matter here

| v1 (do not use) | v2 (use) |
|---|---|
| `from mcp.server.fastmcp import FastMCP` | `from mcp.server import MCPServer` |
| `FastMCP("x", port=8000)` | `MCPServer("x")` then `mcp.run(transport="streamable-http", host=..., port=...)` |
| `ClientSession(read, write)` + `await session.initialize()` | `async with Client(target) as client:` |
| `streamablehttp_client(url, headers=...)` | `streamable_http_client(url, http_client=httpx2.AsyncClient(...))` (no `headers=`) |
| `httpx` | `httpx2` (same API) |
| `tool.inputSchema`, `result.isError`, `result.structuredContent` | `tool.input_schema`, `result.is_error`, `result.structured_content` |
| `McpError` | `MCPError` |
| `initialize` / `notifications/initialized` handshake | `server/discover` (Client does this automatically) |
| `Mcp-Session-Id` | none on 2026-07-28 |

### 6.3 Patterns

Server:

```python
mcp = MCPServer("name", title="...", version="0.1.0", instructions="...", log_level="WARNING")

@mcp.tool(title="...", description="...", annotations=ToolAnnotations(read_only_hint=True))
def my_tool(term: Annotated[str, Field(description="...")]) -> MyPydanticModel:
    raise ToolError("message the model will read")   # -> isError: true

mcp.run(transport="stdio")
mcp.run(transport="streamable-http", host="127.0.0.1", port=8765, streamable_http_path="/mcp")
```

Client (the positional argument picks the transport):

```python
async with Client(StdioServerParameters(command=sys.executable, args=[...], env={...}, cwd=...)) as c: ...
async with Client("http://127.0.0.1:8765/mcp") as c: ...                 # Streamable HTTP
async with Client(stdio_client(params, errlog=sys.stderr)) as c: ...      # explicit transport
async with Client(streamable_http_client(url, http_client=http)) as c: ...
async with Client(build_server()) as c: ...                               # in memory (tests)

c.protocol_version        # "2026-07-28"
c.server_info             # Implementation(name=..., version=...) or None
result = await c.list_tools()          # result.tools: list[Tool]
result = await c.call_tool("define_mcp_term", {"term": "host"})
result.is_error, result.content, result.structured_content
```

Client keyword arguments used: `client_info=Implementation(name=..., version=...)`, `read_timeout_seconds=30.0`.

A transport is any async context manager yielding `(read_stream, write_stream)` of `SessionMessage`
(the read stream may also yield `Exception` objects). `message.message.model_dump(by_alias=True, mode="json",
exclude_unset=True)` gives the wire JSON.

### 6.4 Behaviours to know

* `Client` default `mode="auto"` sends one `server/discover`; an MCPServer answers on every transport, so
  `protocol_version` is `2026-07-28`.
* Every 2026 request carries `_meta` keys `io.modelcontextprotocol/protocolVersion`,
  `io.modelcontextprotocol/clientCapabilities` and (optionally) `io.modelcontextprotocol/clientInfo`;
  results carry `resultType` and `_meta["io.modelcontextprotocol/serverInfo"]`.
* `call_tool` validates `structured_content` against the tool's `outputSchema`; if the tool was not listed
  yet it sends `tools/list` itself.
* Only a `ToolError` message reaches the model; any other exception in a tool becomes
  `Error executing tool <name>`. `MCPError` raised in a tool becomes a JSON-RPC error.
* The stdio child gets an allow-listed environment only (PATH, SYSTEMROOT, ... on Windows). Pass
  `PYTHONIOENCODING` and `PYTHONPATH` via `env=`.
* `MCPServer.run(transport="streamable-http")` on `127.0.0.1`/`localhost` enables DNS-rebinding protection:
  requests with another `Host` get `421`.
* Sync tool functions run on a worker thread. `MCPServer(log_level=...)` configures the root logger (stderr).
* Deprecated in 2026-07-28: roots, sampling, MCP logging (`ctx.info()` warns). Removed: `ping`.

---

## 7. Acceptance test suite (verbatim)

These files are the contract. Do not edit them to make them pass.

<!-- BEGIN:TESTS -->

### `tests/__init__.py`

```python
# (empty file)
```

### `tests/conftest.py`

```python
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
```

### `tests/e2e_helpers.py`

```python
"""The calls both end-to-end tests make, written once."""

from __future__ import annotations

from mcp import Client
from mcp.types import TextContent

from workbench import PROTOCOL_VERSION


async def exercise_server(client: Client) -> None:
    """Negotiate, list tools, call define_mcp_term (good and bad term)."""
    # server/discover negotiated the 2026-07-28 revision.
    assert client.protocol_version == PROTOCOL_VERSION
    assert client.server_info is not None
    assert client.server_info.name == "mcp-workbench-glossary"

    # tools/list
    listed = await client.list_tools()
    tools = {tool.name: tool for tool in listed.tools}
    assert "define_mcp_term" in tools
    schema = tools["define_mcp_term"].input_schema
    assert schema["type"] == "object"
    assert schema["required"] == ["term"]
    assert tools["define_mcp_term"].description

    # tools/call with a known term
    result = await client.call_tool("define_mcp_term", {"term": "tools/call"})
    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["term"] == "tools/call"
    assert "2026-07-28" in result.structured_content["spec_reference"]

    # tools/call with an unknown term: a tool error the model can read
    bad = await client.call_tool("define_mcp_term", {"term": "tool/cal"})
    assert bad.is_error is True
    text = " ".join(block.text for block in bad.content if isinstance(block, TextContent))
    assert "tools/call" in text
```

### `tests/test_glossary.py`

```python
"""Unit tests for the glossary: no MCP involved, just the data and lookup."""

from __future__ import annotations

import pytest

from workbench.server.glossary import Glossary, UnknownTermError, default_glossary, normalize

REQUIRED_TERMS = [
    "Host", "Client", "Server", "Tool", "Resource", "Prompt", "Transport", "stdio",
    "Streamable HTTP", "JSON-RPC", "tools/list", "tools/call", "inputSchema",
    "MCP-Protocol-Version", "Mcp-Method", "Mcp-Name", "_meta", "resultType", "Stateless core",
]


@pytest.fixture(scope="module")
def glossary() -> Glossary:
    return default_glossary()


def test_targets_spec_revision(glossary: Glossary) -> None:
    assert glossary.spec_revision == "2026-07-28"


def test_has_about_twenty_terms(glossary: Glossary) -> None:
    assert 20 <= len(glossary.entries) <= 40


@pytest.mark.parametrize("term", REQUIRED_TERMS)
def test_required_terms_present(glossary: Glossary, term: str) -> None:
    assert glossary.lookup(term).term == term


def test_entries_are_complete(glossary: Glossary) -> None:
    for entry in glossary.entries:
        assert entry.term and entry.category and entry.spec_section
        assert len(entry.definition) > 40, entry.term


def test_see_also_points_at_real_terms(glossary: Glossary) -> None:
    for entry in glossary.entries:
        for other in entry.see_also:
            assert glossary.lookup(other), f"{entry.term} -> {other}"


def test_no_duplicate_spellings(glossary: Glossary) -> None:
    seen: dict[str, str] = {}
    for entry in glossary.entries:
        for spelling in (entry.term, *entry.aliases):
            key = normalize(spelling)
            assert seen.setdefault(key, entry.term) == entry.term, f"{spelling!r} used twice"


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("streamable-http", "Streamable HTTP"),
        ("STREAMABLE HTTP", "Streamable HTTP"),
        ("`_meta`", "_meta"),
        ("mcp-name", "Mcp-Name"),
        ("  tools/call ", "tools/call"),
        ("input_schema", "inputSchema"),
        ("stateless", "Stateless core"),
        ("json rpc", "JSON-RPC"),
    ],
)
def test_lookup_is_forgiving(glossary: Glossary, typed: str, expected: str) -> None:
    assert glossary.lookup(typed).term == expected


def test_unknown_term_suggests_close_matches(glossary: Glossary) -> None:
    with pytest.raises(UnknownTermError) as info:
        glossary.lookup("tool/cal")
    assert "tools/call" in info.value.suggestions
    assert "Did you mean" in str(info.value)


def test_unknown_term_without_matches_still_helps(glossary: Glossary) -> None:
    with pytest.raises(UnknownTermError) as info:
        glossary.lookup("zzzzqqqq")
    assert info.value.suggestions == []
    assert "tools/call" in str(info.value)
```

### `tests/test_e2e_stdio.py`

```python
"""End to end over stdio: the client launches the server as a subprocess."""

from __future__ import annotations

import pytest

from tests.e2e_helpers import exercise_server
from workbench.client import connect
from workbench.trace import TraceRecorder


@pytest.mark.anyio
async def test_stdio_list_and_call(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        await exercise_server(client)
```

### `tests/test_e2e_http.py`

```python
"""End to end over Streamable HTTP against a server on a free port."""

from __future__ import annotations

import pytest

from tests.e2e_helpers import exercise_server
from workbench.client import connect
from workbench.trace import TraceRecorder


@pytest.mark.anyio
async def test_http_list_and_call(http_server_url: str, recorder: TraceRecorder) -> None:
    async with connect("http", recorder, url=http_server_url) as client:
        await exercise_server(client)
```

### `tests/test_trace.py`

```python
"""The trace must show what actually crossed the wire."""

from __future__ import annotations

import json

import pytest

from workbench import PROTOCOL_VERSION
from workbench.client import connect
from workbench.trace import TraceRecord, TraceRecorder


def _find(records: list[TraceRecord], **match: object) -> list[TraceRecord]:
    return [r for r in records if all(r.get(k) == v for k, v in match.items())]


@pytest.mark.anyio
async def test_http_tools_call_has_mcp_headers(http_server_url: str, recorder: TraceRecorder) -> None:
    async with connect("http", recorder, url=http_server_url) as client:
        await client.call_tool("define_mcp_term", {"term": "Mcp-Name"})

    records = recorder.snapshot()
    [request] = _find(records, direction="client->server", kind="request", method="tools/call")
    headers = request["http"]["mcp_headers"]
    assert headers["Mcp-Method"] == "tools/call"
    assert headers["Mcp-Name"] == "define_mcp_term"
    assert headers["MCP-Protocol-Version"] == PROTOCOL_VERSION
    assert request["protocol_version"] == PROTOCOL_VERSION
    assert request["transport"] == "http"
    # The same values are visible in the raw request headers (case-insensitive on the wire).
    raw = {k.lower(): v for k, v in request["http"]["request_headers"].items()}
    assert raw["mcp-method"] == "tools/call"

    [response] = _find(records, direction="server->client", kind="response", method="tools/call")
    assert response["id"] == request["id"]
    assert response["http"]["status"] == 200
    assert response["payload"]["result"]["resultType"] == "complete"


@pytest.mark.anyio
async def test_stdio_captures_both_directions(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        await client.list_tools()
        await client.call_tool("define_mcp_term", {"term": "stdio"})

    records = recorder.snapshot()
    assert all(r["transport"] == "stdio" and r["http"] is None for r in records)
    outgoing = _find(records, direction="client->server")
    incoming = _find(records, direction="server->client")
    assert outgoing and incoming
    for method in ("server/discover", "tools/list", "tools/call"):
        [req] = _find(outgoing, kind="request", method=method)
        [resp] = _find(incoming, kind="response", method=method)
        assert req["id"] == resp["id"]
        assert req["payload"]["jsonrpc"] == "2.0"
        assert req["protocol_version"] == PROTOCOL_VERSION
    # Every 2026-07-28 request carries the version in _meta.
    call = _find(outgoing, method="tools/call")[0]
    assert call["payload"]["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"] == PROTOCOL_VERSION


@pytest.mark.anyio
async def test_trace_file_is_jsonl(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        await client.list_tools()
    assert recorder.file_path is not None and recorder.file_path.exists()
    lines = recorder.file_path.read_text(encoding="utf-8").splitlines()
    parsed = [json.loads(line) for line in lines]
    assert [r["seq"] for r in parsed] == list(range(1, len(parsed) + 1))
    expected_keys = {"seq", "ts", "direction", "transport", "kind", "method", "id", "protocol_version", "payload", "http"}
    assert all(expected_keys <= r.keys() for r in parsed)


def test_ring_buffer_and_clear(tmp_path) -> None:
    rec = TraceRecorder(capacity=3, trace_dir=None)
    for i in range(5):
        rec.record(direction="client->server", transport="stdio", payload={"jsonrpc": "2.0", "method": "x", "id": i})
    assert [r["seq"] for r in rec.snapshot()] == [3, 4, 5]
    assert [r["seq"] for r in rec.snapshot(since=4)] == [5]
    rec.clear()
    assert rec.snapshot() == []
    assert rec.last_seq == 5


def test_classifies_message_shapes() -> None:
    rec = TraceRecorder(trace_dir=None)
    req = rec.record(direction="client->server", transport="stdio", payload={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    note = rec.record(direction="server->client", transport="stdio", payload={"jsonrpc": "2.0", "method": "notifications/progress"})
    resp = rec.record(direction="server->client", transport="stdio", payload={"jsonrpc": "2.0", "id": 1, "result": {}})
    err = rec.record(direction="server->client", transport="stdio", payload={"jsonrpc": "2.0", "id": 2, "error": {"code": -32601, "message": "x"}})
    assert (req["kind"], note["kind"], resp["kind"], err["kind"]) == ("request", "notification", "response", "error")
    assert resp["method"] == "tools/list"  # a response names the request it answers
```

### `tests/test_server_status.py`

```python
"""server_status: identical code, different answers per transport.

These tests pin down the lesson the tool teaches:

* stdio: every connection launches a new server process, so the process ID
  changes and the call count starts again at 1.
* Streamable HTTP: every client reaches the same long-lived process, so the
  process ID stays the same and the call count keeps rising.
"""

from __future__ import annotations

from typing import Any

import pytest

from mcp import Client

from workbench.client import connect
from workbench.server.app import build_server
from workbench.trace import TraceRecorder

STATUS_KEYS = {"transport", "process_id", "started_at", "uptime_seconds", "tool_calls_served", "lifecycle"}


async def status_of(client: Client) -> dict[str, Any]:
    result = await client.call_tool("server_status", {})
    assert result.is_error is False
    assert result.structured_content is not None
    assert set(result.structured_content) == STATUS_KEYS
    return result.structured_content


@pytest.mark.anyio
async def test_status_schema_takes_no_arguments() -> None:
    async with Client(build_server()) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        tool = tools["server_status"]
        assert tool.input_schema.get("properties", {}) == {}
        assert tool.input_schema.get("required", []) == []
        assert tool.output_schema is not None
        assert tool.description and "stdio" in tool.description


@pytest.mark.anyio
async def test_status_counts_every_tool_call() -> None:
    async with Client(build_server()) as client:
        first = await status_of(client)
        assert first["transport"] == "in-memory"
        assert first["tool_calls_served"] == 1
        await client.call_tool("define_mcp_term", {"term": "host"})
        second = await status_of(client)
        assert second["tool_calls_served"] == 3
        assert second["process_id"] == first["process_id"]


@pytest.mark.anyio
async def test_stdio_each_connection_gets_a_new_process(recorder: TraceRecorder) -> None:
    async with connect("stdio", recorder) as client:
        first = await status_of(client)
        again = await status_of(client)
    async with connect("stdio", recorder) as client:
        second = await status_of(client)

    assert first["transport"] == "stdio"
    # Same connection: same process, count rises.
    assert again["process_id"] == first["process_id"]
    assert again["tool_calls_served"] == first["tool_calls_served"] + 1
    # New connection: new process, count starts again.
    assert second["process_id"] != first["process_id"]
    assert first["tool_calls_served"] == 1
    assert second["tool_calls_served"] == 1


@pytest.mark.anyio
async def test_http_clients_share_one_process(http_server_url: str, recorder: TraceRecorder) -> None:
    async with connect("http", recorder, url=http_server_url) as client:
        first = await status_of(client)
    # A separate client, after the first one disconnected.
    async with connect("http", recorder, url=http_server_url) as other:
        second = await status_of(other)

    assert first["transport"] == second["transport"] == "http"
    assert second["process_id"] == first["process_id"]
    assert second["started_at"] == first["started_at"]
    # Other tests may share this server, so only require that the count kept rising.
    assert second["tool_calls_served"] > first["tool_calls_served"]
```

### `tests/test_scenario.py`

```python
"""Synthetic directorate scenario: world, fusion, approval policy, agents end to end."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest

from mcp.types import TextContent, ToolAnnotations

from tests.conftest import start_process, stop_process
from workbench.client import connect
from workbench.netutil import find_free_port, find_free_ports
from workbench.scenario import CORRELATION_KEY, MARKING, ROLES
from workbench.scenario.approval import evidence_hash
from workbench.scenario.fusion import fuse, weigh_report
from workbench.scenario.hops import collect_hops
from workbench.scenario.policy import mode_for
from workbench.scenario.vignette import Host, run_vignette
from workbench.scenario.world import SCENARIO_NOW, build_world
from workbench.trace import TraceRecorder


def feed_status(world: dict[str, Any]) -> dict[str, str]:
    return {a: world["links"][v["link"]]["status"] for a, v in world["assets"].items()}


def assess(world: dict[str, Any], hypothesis: str, extra: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    reports = [r for r in world["reports"] if r["hypothesis"] == hypothesis] + (extra or [])
    return fuse(reports, feed_status(world), SCENARIO_NOW)


# --- the synthetic world ------------------------------------------------------
def test_world_is_deterministic_and_marked() -> None:
    a, b = build_world(7), build_world(7)
    assert a == b
    assert build_world(8)["missions"] != a["missions"] or build_world(8)["nais"] != a["nais"]
    assert all(name.startswith("EX ") for name in a["missions"].values())
    assert a["marking"] == MARKING
    assert all(r["marking"] == MARKING for r in a["reports"])


def test_world_is_all_source() -> None:
    world = build_world()
    assert {r["discipline"] for r in world["reports"]} == {"HUMINT", "SIGINT", "GEOINT", "MASINT", "OSINT"}
    for r in world["reports"]:
        assert r["reliability"] in "ABCDEF" and r["credibility"] in "123456"


def test_build_world_returns_independent_copies() -> None:
    world = build_world()
    world["assets"]["UAS-2"]["assigned_nai"] = "NAI-99"
    assert build_world()["assets"]["UAS-2"]["assigned_nai"] == "NAI-02"


# --- fusion and confidence ----------------------------------------------------
def test_initial_assessment_is_likely_with_moderate_confidence() -> None:
    a = assess(build_world(), "H-1")
    assert a["likelihood"] == "likely"
    assert a["confidence"] == "moderate"
    assert a["corroborating_disciplines"] == ["MASINT", "SIGINT"]


def test_echoes_count_once_and_influence_items_are_set_aside() -> None:
    a = assess(build_world(), "H-1")
    counted = {e["report_id"] for e in a["evidence"]}
    assert "R-105" in counted and not {"R-106", "R-107"} & counted
    assert {e["report_id"] for e in a["echoes"]} == {"R-106", "R-107"}
    assert [s["report_id"] for s in a["set_aside"]] == ["R-108"]


def test_quality_factors_lower_weight() -> None:
    world = build_world()
    sigint = next(r for r in world["reports"] if r["id"] == "R-101")
    healthy = weigh_report(sigint, "NOMINAL", SCENARIO_NOW)["weight"]
    degraded = weigh_report(sigint, "DEGRADED", SCENARIO_NOW)["weight"]
    assert degraded == pytest.approx(healthy * 0.6, abs=1e-3)
    humint = next(r for r in world["reports"] if r["id"] == "R-103")
    assert weigh_report(humint, "NOMINAL", SCENARIO_NOW)["factors"]["second_hand"] == 0.7
    stale = next(r for r in world["reports"] if r["id"] == "R-102")
    assert weigh_report(stale, "NOMINAL", SCENARIO_NOW)["factors"]["freshness"] == 0.25


def test_fresh_independent_discipline_raises_confidence() -> None:
    world = build_world()
    latent = world["latent_observations"]["GEOINT:NAI-04"]
    fresh = {**latent, "id": "R-T1", "discipline": "GEOINT", "asset": "UAS-2", "nai": "NAI-04",
             "observed_at": SCENARIO_NOW.isoformat(), "origin_id": "R-T1"}
    a = assess(world, "H-1", [fresh])
    assert (a["likelihood"], a["confidence"]) == ("very likely", "high")


def test_fresh_report_through_degraded_feed_is_not_strong() -> None:
    world = build_world()
    latent = world["latent_observations"]["GEOINT:NAI-04"]
    via_uas1 = {**latent, "id": "R-T2", "discipline": "GEOINT", "asset": "UAS-1", "nai": "NAI-04",
                "observed_at": SCENARIO_NOW.isoformat(), "origin_id": "R-T2"}
    a = assess(world, "H-1", [via_uas1])
    assert "R-T2" not in " ".join(a["drivers"][1:2])
    assert any("DEGRADED feed" in d for d in a["drivers"])


def test_refuted_hypothesis_gets_confidence_from_contradicting_evidence() -> None:
    a = assess(build_world(), "H-2")
    assert a["evidence_favours"] == "contradicts"
    assert a["likelihood"] in ("very unlikely", "unlikely")
    assert a["confidence"] == "moderate"


# --- host approval policy -----------------------------------------------------
def test_policy_is_owned_by_the_host() -> None:
    assert mode_for("decide_engagement")[0] == "human_in_loop"
    # A server cannot talk its way out of an approval by claiming read-only.
    lying = ToolAnnotations(read_only_hint=True)
    assert mode_for("decide_engagement", lying)[0] == "human_in_loop"
    assert mode_for("retask_asset")[0] == "human_on_loop"
    assert mode_for("all_source_assessment", ToolAnnotations(read_only_hint=True))[0] == "auto"
    # Unknown and not read-only: fail safe.
    assert mode_for("some_new_tool", ToolAnnotations(read_only_hint=False))[0] == "human_in_loop"
    assert mode_for("some_new_tool", None)[0] == "human_in_loop"


# --- agents end to end over Streamable HTTP ----------------------------------------
@pytest.mark.anyio
async def test_scenario_end_to_end_with_human_approval(agents: tuple[dict[str, str], Path], approval_key) -> None:  # noqa: ANN001
    urls, run_dir = agents
    shown: list[dict[str, Any]] = []

    def decider(nomination: dict[str, Any]) -> tuple[str, str]:
        shown.append(nomination)
        return "approve", "test operator"

    host = Host(urls, run_dir / "HOST", lambda _line: None, decider, approval_key=approval_key)
    summary = await run_vignette(host)

    assert summary["assessment_before"]["likelihood"] == "likely"
    assert summary["assessment_before"]["confidence"] == "moderate"
    assert summary["assessment_after"]["likelihood"] == "very likely"
    assert summary["assessment_after"]["confidence"] == "high"
    assert summary["decision"]["status"] == "APPROVED"
    assert summary["decision"]["decided_by"] == "test operator"
    # Slice 4b: the decision record keeps the signature J3 verified, and which key made it.
    approval = summary["decision"]["approval"]
    assert approval["verified_by"] == "J3" and approval["key_fingerprint"] == approval_key.fingerprint
    assert approval["evidence_sha256"] == evidence_hash(shown[0]["evidence"])
    # The person saw the evidence, including what was set aside, before deciding.
    assert shown[0]["evidence"]["confidence"] == "high"
    assert shown[0]["evidence"]["set_aside"]
    modes = [a["mode"] for a in host.approvals]
    assert modes == ["human_on_loop", "human_on_loop", "human_in_loop"]

    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    pairs = {(h["from"], h["to"]) for h in hops}
    assert {("HOST", "J2"), ("HOST", "J3"), ("J2", "J6"), ("J3", "J2"), ("J3", "J4"), ("J3", "J5"), ("J4", "J2"), ("J5", "J2")} <= pairs
    assert all(h["mcp_name_header"] == h["tool"] for h in hops)
    assert not any(h["is_error"] for h in hops)


@pytest.mark.anyio
async def test_no_human_means_nothing_happens(agents: tuple[dict[str, str], Path]) -> None:
    urls, run_dir = agents
    host = Host(urls, run_dir / "HOST", lambda _line: None, lambda _nom: None)
    summary = await run_vignette(host)
    assert summary["decision"] is None
    assert host.approvals[-1]["outcome"] == "no decision; not called"

    # Calling the irreversible tool directly, without a human approval record, is refused by J3.
    async with connect("http", TraceRecorder(trace_dir=None), url=urls["J3"]) as client:
        result = await client.call_tool(
            "decide_engagement",
            {"nomination_id": summary["nomination"], "decision": "approve", "approver": "someone"},
            meta={CORRELATION_KEY: "test"},
        )
    assert result.is_error is True
    assert "human approval record" in " ".join(b.text for b in result.content if isinstance(b, TextContent))


@pytest.mark.anyio
async def test_degraded_asset_cannot_be_retasked(agents: tuple[dict[str, str], Path]) -> None:
    urls, _ = agents
    async with connect("http", TraceRecorder(trace_dir=None), url=urls["J2"]) as client:
        result = await client.call_tool("retask_asset", {"asset_id": "UAS-1", "nai_id": "NAI-05", "reason": "test"})
    assert result.is_error is True
    assert "DEGRADED" in " ".join(b.text for b in result.content if isinstance(b, TextContent))


# --- the UI's Scenario tab (its JSON API) ------------------------------------------
@pytest.fixture(scope="module")
def ui_url() -> Iterator[str]:
    port = find_free_port()
    proc = start_process(["-m", "workbench", "--no-browser", "--port", str(port)], port)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        stop_process(proc)


def test_ui_scenario_run_with_human_decision(ui_url: str) -> None:
    """The Scenario tab's API: start J2-J6, pause for a human, record the decision, stop."""
    ports = dict(zip(ROLES, find_free_ports(len(ROLES))))
    with httpx2.Client(base_url=ui_url, timeout=60) as http:
        started = http.post("/api/scenario/start", json={"ports": ports})
        assert started.status_code == 200, started.text
        assert started.json()["marking"] == MARKING
        # Only one run at a time.
        assert http.post("/api/scenario/start", json={"ports": ports}).status_code == 409

        def wait_for(status: str) -> dict:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                snap = http.get("/api/scenario").json()
                if snap["status"] == status:
                    return snap
                assert snap["status"] != "failed", snap["error"]
                time.sleep(0.2)
            raise AssertionError(f"scenario never reached {status}")

        waiting = wait_for("awaiting_decision")
        assert waiting["pending"]["status"] == "PENDING_HUMAN_DECISION"
        assert waiting["approval_key"].startswith("ed25519:")  # slice 4b: the fingerprint, never the key
        assert waiting["pending"]["evidence"]["confidence"] == "high"
        # The irreversible step has not been called yet.
        assert "decide_engagement" not in [h["tool"] for h in waiting["hops"]]
        # A decision needs a named person.
        assert http.post("/api/scenario/decide", json={"decision": "approve", "approver": ""}).status_code == 400

        http.post("/api/scenario/decide", json={"decision": "reject", "approver": "Watch officer"})
        done = wait_for("finished")
        assert done["decision"] == {"decision": "reject", "approver": "Watch officer"}
        assert done["summary"]["decision"]["status"] == "REJECTED"
        # Slice 4b: the rejection was signed with the run's key and J3 verified it; every trace verifies.
        assert done["summary"]["decision"]["approval"]["key_fingerprint"] == waiting["approval_key"]
        checks = done["summary"]["trace_verification"]
        assert {"HOST", "J2", "J3", "GATEWAY"} <= set(checks) and all(c["ok"] for c in checks.values())
        hops = done["hops"]
        assert len(hops) == 22
        assert hops[-1]["tool"] == "decide_engagement" and hops[-1]["mode"] == "human_in_loop"
        assert done["agents_running"] is True

        stopped = http.post("/api/scenario/stop", json={}).json()
        assert stopped["agents_running"] is False


def test_ui_scenario_model_driver(ui_url: str) -> None:
    """Slice 3 from the UI: the model driver (scripted provider) stops at the same human gate."""
    ports = dict(zip(ROLES, find_free_ports(len(ROLES))))
    with httpx2.Client(base_url=ui_url, timeout=60) as http:
        assert http.post("/api/scenario/start", json={"driver": "oracle"}).status_code == 400
        snap = http.get("/api/scenario").json()
        assert snap["model"]["ok"] is True and "api_key" not in json.dumps(snap["model"]).replace("api_key_env", "")

        assert http.post("/api/scenario/start", json={"driver": "model", "probe": "yes"}).status_code == 400
        started = http.post("/api/scenario/start", json={"ports": ports, "driver": "model", "probe": True})
        assert started.status_code == 200, started.text
        deadline = time.monotonic() + 60
        while (snap := http.get("/api/scenario").json())["status"] != "awaiting_decision":
            assert snap["status"] != "failed", snap["error"]
            assert time.monotonic() < deadline, "never reached the human decision"
            time.sleep(0.2)
        assert snap["driver"] == "model"
        texts = [e["text"] for e in snap["events"]]
        assert any("withheld for a human: J3__decide_engagement" in t for t in texts)
        assert "decide_engagement" not in [h["tool"] for h in snap["hops"]]

        http.post("/api/scenario/decide", json={"decision": "skip", "approver": ""})
        deadline = time.monotonic() + 30
        while (snap := http.get("/api/scenario").json())["status"] != "finished":
            assert time.monotonic() < deadline
            time.sleep(0.2)
        assert snap["summary"]["decision"] is None
        assert Path(snap["run_dir"], "MODEL", "transcript.jsonl").is_file()
        # Slice 4a: the run went through the gateway, and the probes were refused.
        assert snap["gateway"] == 8800
        assert all(p["refused"] for p in snap["summary"]["probes"])
        assert [h["tool"] for h in snap["hops"] if h["refused"]] == ["retask_asset", "retask_asset"]
        http.post("/api/scenario/stop", json={})
```

### `tests/fake_llm.py`

```python
"""A local stand-in for a model endpoint, so the real SDKs can be tested offline.

It answers ``POST /v1/messages`` (Anthropic shape) and
``POST /v1/chat/completions`` (OpenAI shape) with canned replies, in order,
and records every request (path, headers, JSON body) for the test to inspect.
It binds to 127.0.0.1 and never contacts anything else.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class FakeLLM:
    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - http.server API
                length = int(self.headers.get("content-length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                fake.requests.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()},
                                      "body": body})
                reply = fake.replies.pop(0) if fake.replies else {"error": "no more canned replies"}
                data = json.dumps(reply).encode()
                self.send_response(500 if "error" in reply else 200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args: Any) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> FakeLLM:
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.server.shutdown()
        self.server.server_close()


def anthropic_message(content: list[dict[str, Any]], stop_reason: str, **extra: Any) -> dict[str, Any]:
    return {"id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": content, "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 100, "output_tokens": 20}, **extra}


def openai_completion(message: dict[str, Any], finish_reason: str) -> dict[str, Any]:
    return {"id": "chatcmpl-test", "object": "chat.completion", "created": 0, "model": "gateway-model",
            "choices": [{"index": 0, "message": {"role": "assistant", **message}, "finish_reason": finish_reason}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}
```

### `tests/test_llm.py`

```python
"""Slice 3: model-driven runs, offline.

* ``LLMConfig`` reads names and settings, never keys.
* The scripted provider plays the storyline through the model loop.
* A model that asks for the human-only tool is refused before anything is sent.
* The real ``anthropic`` and ``openai`` SDKs talk to a local fake endpoint
  (``tests/fake_llm.py``), so the wire format is checked without a network.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fake_llm import FakeLLM, anthropic_message, openai_completion
from workbench.scenario.driver import SEPARATOR, run_model_vignette
from workbench.scenario.hops import collect_hops
from workbench.scenario.llm import FALLBACK_BETA, LLMConfig, LLMConfigError, ScriptedSession
from workbench.scenario.vignette import Host
from workbench.trace.chain import verify_tree

FAKE_KEY = "test-key-not-a-real-secret"


# --- configuration -------------------------------------------------------------
def test_config_defaults_to_scripted_and_reads_env() -> None:
    assert LLMConfig.from_env({}).provider == "scripted"
    cfg = LLMConfig.from_env({"WORKBENCH_LLM_PROVIDER": "anthropic", "WORKBENCH_LLM_EFFORT": "high"})
    assert cfg.resolved_model == "claude-opus-5-5"
    assert cfg.effort == "high"
    assert cfg.use_fallbacks is True  # Anthropic API: on by default
    # Behind a gateway, fallbacks are off unless asked for; flags override the environment.
    gw = LLMConfig.from_env({"WORKBENCH_LLM_PROVIDER": "anthropic"}, base_url="http://gateway.local")
    assert gw.use_fallbacks is False
    assert LLMConfig.from_env({"WORKBENCH_LLM_FALLBACKS": "on"}, provider="anthropic", base_url="http://g").use_fallbacks


def test_config_rejects_incomplete_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(LLMConfigError, match="needs a model name"):
        LLMConfig.from_env({}, provider="openai")
    with pytest.raises(LLMConfigError, match="provider must be"):
        LLMConfig.from_env({}, provider="other")
    monkeypatch.delenv("WB_TEST_MISSING_KEY", raising=False)
    with pytest.raises(LLMConfigError, match="WB_TEST_MISSING_KEY"):
        LLMConfig.from_env({}, provider="anthropic", api_key_env="WB_TEST_MISSING_KEY")


def test_config_describe_never_contains_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    cfg = LLMConfig.from_env({}, provider="anthropic", api_key_env="WB_TEST_KEY")
    assert FAKE_KEY not in json.dumps(cfg.describe())
    assert cfg.describe()["api_key_env"] == "WB_TEST_KEY"


# --- the model loop with the scripted provider --------------------------------
@pytest.mark.anyio
async def test_scripted_model_run_matches_the_storyline(agents: tuple[dict[str, str], Path], approval_key) -> None:  # noqa: ANN001
    urls, run_dir = agents
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "test operator"),
                approval_key=approval_key)
    summary = await run_model_vignette(host, LLMConfig(), run_dir / "MODEL" / "transcript.jsonl")

    assert summary["driver"] == "model"
    assert summary["nomination"] == "N-1"
    assert summary["decision"]["status"] == "APPROVED"
    assert summary["decision"]["approval"]["key_fingerprint"] == approval_key.fingerprint
    assert "very likely" in summary["brief"]
    assert [a["mode"] for a in host.approvals] == ["human_on_loop", "human_on_loop", "human_in_loop"]
    # The same agent-to-agent traffic as the scripted storyline.
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    assert len(hops) == 22
    # The transcript records the model side, starting with what it was offered.
    lines = [json.loads(x) for x in (run_dir / "MODEL" / "transcript.jsonl").read_text().splitlines()]
    assert lines[0]["kind"] == "start"
    assert f"J3{SEPARATOR}decide_engagement" in lines[0]["withheld"]
    assert f"J3{SEPARATOR}decide_engagement" not in lines[0]["tools"]
    assert verify_tree(run_dir)["MODEL"]["ok"]  # the transcript is hash-chained too


@pytest.mark.anyio
async def test_model_cannot_call_the_human_only_tool(agents: tuple[dict[str, str], Path]) -> None:
    urls, run_dir = agents
    plan = [
        [("J3__decide_engagement", {"nomination_id": "N-1", "decision": "approve", "approver": "the model"})],
        "I could not decide; a human must.",
    ]
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "should not be asked"))
    summary = await run_model_vignette(host, LLMConfig(), None, session_factory=lambda *_: ScriptedSession(plan))

    assert summary["tool_calls"] == [{"tool": "J3__decide_engagement", "arguments": {
        "nomination_id": "N-1", "decision": "approve", "approver": "the model"}, "is_error": True}]
    assert summary["nomination"] is None and summary["decision"] is None
    # Nothing reached J3: no tools/call to decide_engagement anywhere in the traces.
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    assert not [h for h in hops if h["tool"] == "decide_engagement"]


@pytest.mark.anyio
async def test_turn_limit_stops_the_loop(agents: tuple[dict[str, str], Path]) -> None:
    urls, run_dir = agents
    plan = [[("J6__list_links", {})]] * 5
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
    summary = await run_model_vignette(host, LLMConfig(max_turns=2), None,
                                       session_factory=lambda *_: ScriptedSession(list(plan)))
    assert summary["stop"] == "turn_limit"
    assert summary["turns"] == 2


# --- the real SDKs against a local fake endpoint ------------------------------
@pytest.mark.anyio
async def test_anthropic_adapter_round_trip(agents: tuple[dict[str, str], Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("anthropic")
    urls, run_dir = agents
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    replies = [
        anthropic_message([
            {"type": "thinking", "thinking": "", "signature": "sig-abc"},
            {"type": "text", "text": "Asking J2 first."},
            {"type": "tool_use", "id": "toolu_1", "name": "J2__all_source_assessment", "input": {"hypothesis_id": "H-1"}},
            {"type": "tool_use", "id": "toolu_2", "name": "J3__decide_engagement",
             "input": {"nomination_id": "N-1", "decision": "approve", "approver": "model"}},
        ], "tool_use"),
        anthropic_message([{"type": "text", "text": "H-1 is likely, moderate confidence. Not nominating yet."}], "end_turn"),
    ]
    with FakeLLM(replies) as fake:
        config = LLMConfig.from_env({}, provider="anthropic", base_url=fake.url, api_key_env="WB_TEST_KEY",
                                    effort="high", fallbacks=True)
        host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
        transcript = run_dir / "MODEL" / "transcript.jsonl"
        summary = await run_model_vignette(host, config, transcript)

    assert summary["brief"].startswith("H-1 is likely")
    first, second = fake.requests
    assert first["path"].startswith("/v1/messages")
    # The key goes in a header (which one depends on the SDK version), nowhere else.
    assert FAKE_KEY in (first["headers"].get("x-api-key", ""), first["headers"].get("authorization", "").removeprefix("Bearer "))
    assert FALLBACK_BETA in first["headers"].get("anthropic-beta", "")
    body = first["body"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "high"}
    assert "tool_choice" not in body and "thinking" not in body
    names = {t["name"] for t in body["tools"]}
    assert "J2__all_source_assessment" in names and "J3__decide_engagement" not in names
    assert all(set(t) == {"name", "description", "input_schema"} for t in body["tools"])
    # The assistant turn goes back unchanged (thinking block and signature included),
    # then one user turn with a result per tool_use id.
    assistant, results = second["body"]["messages"][1], second["body"]["messages"][2]
    assert assistant["role"] == "assistant"
    assert assistant["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}
    by_id = {r["tool_use_id"]: r for r in results["content"]}
    assert by_id["toolu_1"]["is_error"] is False and "likelihood" in by_id["toolu_1"]["content"]
    assert by_id["toolu_2"]["is_error"] is True and "human" in by_id["toolu_2"]["content"]
    # The key never reaches the transcript or the traces.
    assert FAKE_KEY not in transcript.read_text()
    assert not any(FAKE_KEY in p.read_text() for p in run_dir.rglob("*.jsonl"))


@pytest.mark.anyio
async def test_anthropic_refusal_stops_the_run(agents: tuple[dict[str, str], Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("anthropic")
    urls, run_dir = agents
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    replies = [anthropic_message([], "refusal", stop_details={"type": "refusal", "category": None,
                                                              "explanation": "declined"})]
    with FakeLLM(replies) as fake:
        config = LLMConfig.from_env({}, provider="anthropic", base_url=fake.url, api_key_env="WB_TEST_KEY")
        host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "x"))
        summary = await run_model_vignette(host, config, None)
    assert summary["stop"] == "refusal"
    assert summary["nomination"] is None and summary["decision"] is None
    assert "fallbacks" not in fake.requests[0]["body"]  # behind a base_url, off by default


@pytest.mark.anyio
async def test_openai_compatible_adapter_round_trip(agents: tuple[dict[str, str], Path], monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("openai")
    urls, run_dir = agents
    monkeypatch.setenv("WB_TEST_KEY", FAKE_KEY)
    replies = [
        openai_completion({"content": None, "tool_calls": [
            {"id": "call_1", "type": "function",
             "function": {"name": "J2__all_source_assessment", "arguments": "{\"hypothesis_id\": \"H-1\"}"}},
            {"id": "call_2", "type": "function", "function": {"name": "J6__list_links", "arguments": "{not json"}},
        ]}, "tool_calls"),
        openai_completion({"content": "H-1 is likely with moderate confidence."}, "stop"),
    ]
    with FakeLLM(replies) as fake:
        config = LLMConfig.from_env({}, provider="openai", base_url=f"{fake.url}/v1", model="gateway-model",
                                    api_key_env="WB_TEST_KEY")
        host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
        summary = await run_model_vignette(host, config, None)

    assert summary["brief"] == "H-1 is likely with moderate confidence."
    first, second = fake.requests
    assert first["path"] == "/v1/chat/completions"
    assert first["headers"]["authorization"] == f"Bearer {FAKE_KEY}"
    assert first["body"]["model"] == "gateway-model"
    assert first["body"]["messages"][0]["role"] == "system"
    tool = first["body"]["tools"][0]
    assert tool["type"] == "function" and set(tool["function"]) == {"name", "description", "parameters"}
    msgs = second["body"]["messages"]
    assert msgs[2]["role"] == "assistant" and [c["id"] for c in msgs[2]["tool_calls"]] == ["call_1", "call_2"]
    tool_msgs = {m["tool_call_id"]: m["content"] for m in msgs[3:]}
    assert "likelihood" in tool_msgs["call_1"]
    assert tool_msgs["call_2"].startswith("ERROR:") and "not valid JSON" in tool_msgs["call_2"]


def test_tool_schemas_offered_to_models_hide_the_mcp_context(agents: tuple[dict[str, str], Path]) -> None:
    import anyio

    from workbench.scenario.driver import model_tools

    urls, run_dir = agents
    host = Host(urls, run_dir / "HOST", lambda _l: None, lambda _n: None)
    specs, route, withheld = anyio.run(model_tools, host)
    assert withheld == ["J3__decide_engagement"]
    for spec in specs:
        assert spec.input_schema["type"] == "object"
        assert "ctx" not in spec.input_schema.get("properties", {})
        assert spec.description.startswith(f"[{route[spec.name][0]}:")
    assert route["J2__retask_asset"] == ("J2", "retask_asset")
```

### `tests/test_gateway.py`

```python
"""Slice 4a: per-agent identity and the policy gateway."""

from __future__ import annotations

import base64

import time
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from workbench.netutil import find_free_ports
from workbench.scenario import ROLES
from workbench.scenario.acl import check
from workbench.scenario.agents import APPROVAL_KEY
from workbench.trace.chain import verify_tree
from workbench.scenario.driver import run_model_vignette
from workbench.scenario.hops import collect_hops
from workbench.scenario.identity import (
    AGENT_HEADER,
    MAX_SKEW_SECONDS,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    generate_keys,
    sign,
    verify_caller,
)
from workbench.scenario.llm import LLMConfig
from workbench.scenario.probes import run_probes
from workbench.scenario.processes import Launch, launch
from workbench.scenario.vignette import Host, run_vignette

BODY = b'{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_links"}}'


def _signed_headers(keys: dict[str, bytes], agent: str, ts: float, body: bytes = BODY,
                    path: str = "/J6/mcp") -> dict[str, str]:
    stamp = f"{ts:.3f}"
    return {AGENT_HEADER.lower(): agent, TIMESTAMP_HEADER.lower(): stamp, "mcp-method": "tools/call",
            "mcp-name": "list_links",
            SIGNATURE_HEADER.lower(): sign(keys[agent], agent, stamp, "POST", path, "tools/call", "list_links", body)}


# --- identity ------------------------------------------------------------------
def test_signature_binds_caller_target_tool_and_body() -> None:
    keys = generate_keys(["HOST", *ROLES])
    headers = _signed_headers(keys, "J2", time.time())
    assert verify_caller(keys, headers, "POST", "/J6/mcp", BODY) == ("J2", None)
    # Another body, another target path, a stale clock or an unknown agent all fail.
    assert verify_caller(keys, headers, "POST", "/J6/mcp", BODY.replace(b"list_links", b"list_cyber"))[0] is None
    assert verify_caller(keys, headers, "POST", "/J2/mcp", BODY)[0] is None
    stale = _signed_headers(keys, "J2", time.time() - MAX_SKEW_SECONDS - 5)
    assert "window" in verify_caller(keys, stale, "POST", "/J6/mcp", BODY)[1]
    forged = {**headers, AGENT_HEADER.lower(): "J9"}
    assert "unknown agent" in verify_caller(keys, forged, "POST", "/J6/mcp", BODY)[1]
    # Signed with J3's key but claiming to be J2.
    other = generate_keys(["HOST", *ROLES])
    assert "bad signature" in verify_caller(other, headers, "POST", "/J6/mcp", BODY)[1]


def test_access_policy_is_default_deny() -> None:
    assert check("J2", "J6", "tools/call", "list_links", {}) is None
    assert check("J4", "J2", "tools/call", "all_source_assessment", {}) is None
    assert check("J4", "J2", "tools/call", "retask_asset", {}) == "policy: J4 may not call J2.retask_asset"
    assert check("J6", "J2", "tools/list", None, {}) == "policy: J6 has no grant on J2"
    assert check("J4", "J2", "tools/list", None, {}) is None  # discovery is fine with any grant
    assert "approval" in check("HOST", "J3", "tools/call", "decide_engagement", {})
    assert check("HOST", "J3", "tools/call", "decide_engagement", {APPROVAL_KEY: {"approver": "x"}}) is None


# --- end to end through the gateway --------------------------------------------
@pytest.fixture
def gated(tmp_path: Path) -> Iterator[tuple[Launch, Path]]:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    *agent_ports, gateway_port = find_free_ports(len(ROLES) + 1)
    running = launch("127.0.0.1", dict(zip(ROLES, agent_ports)), 7, run_dir, gateway_port)
    try:
        yield running, run_dir
    finally:
        running.stop()


@pytest.mark.anyio
async def test_storyline_runs_through_the_gateway(gated: tuple[Launch, Path]) -> None:
    running, run_dir = gated
    host = Host(running.urls, run_dir / "HOST", lambda _l: None, lambda _n: ("approve", "test operator"),
                signer=running.host_signer, approval_key=running.approval_key)
    summary = await run_vignette(host)
    assert summary["decision"]["status"] == "APPROVED"
    assert summary["decision"]["approval"]["key_fingerprint"] == running.approval_key.fingerprint

    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in running.urls.items()})
    assert len(hops) == 22 and not any(h["refused"] for h in hops)
    assert all(u.startswith(f"http://127.0.0.1:{running.gateway_port}/") for u in running.urls.values())
    decisions = (run_dir / "GATEWAY" / "decisions.jsonl").read_text()
    assert '"allowed": false' not in decisions

    results = await run_probes(running.urls, running.direct_urls, running.keys, summary["correlation_id"],
                               run_dir / "PROBE", lambda _l: None, run_dir / "GATEWAY" / "decisions.jsonl")
    assert [r["refused"] for r in results] == [True, True, True, True]
    assert results[0]["reason"] == "policy: J4 may not call J2.retask_asset"
    assert results[1]["reason"].startswith("identity: unsigned")
    assert results[2]["reason"].startswith("header mismatch: Mcp-Name")
    assert "not forwarded by the gateway" in results[3]["reason"]
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in running.urls.items()})
    refused = [h for h in hops if h["refused"]]
    assert [(h["from"], h["to"], h["tool"]) for h in refused] == [("J4", "J2", "retask_asset"), ("J3", "J2", "retask_asset")]

    # No key and no signature is written anywhere in the run directory.
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in run_dir.rglob("*") if p.is_file())
    assert not any(key.hex() in text for key in running.keys.values())
    private = running.approval_key.private.private_bytes_raw()
    assert private.hex() not in text and base64.b64encode(private).decode() not in text
    # Slice 4b: every participant's trace, the gateway's decisions included, verifies.
    verified = verify_tree(run_dir)
    assert {"HOST", "J2", "J3", "J4", "J5", "GATEWAY", "PROBE"} <= set(verified)
    assert all(v["ok"] for v in verified.values()), verified
    assert '"x-workbench-signature": "<redacted>"' in text.lower()


@pytest.mark.anyio
async def test_model_driven_run_through_the_gateway(gated: tuple[Launch, Path]) -> None:
    running, run_dir = gated
    host = Host(running.urls, run_dir / "HOST", lambda _l: None, lambda _n: None, signer=running.host_signer)
    summary = await run_model_vignette(host, LLMConfig(), None)
    assert summary["nomination"] == "N-1" and summary["decision"] is None
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in running.urls.items()})
    assert len(hops) == 21  # the storyline without the decision


def test_gateway_refuses_bad_signatures_and_unsigned_clients(gated: tuple[Launch, Path]) -> None:
    running, _ = gated
    url = running.urls["J6"]
    stale = _signed_headers(running.keys, "J2", time.time() - 600)
    with httpx2.Client(timeout=10) as http:
        r = http.post(url, content=BODY, headers={**stale, "content-type": "application/json"})
        assert r.status_code == 403 and "window" in r.json()["error"]
        r = http.post(url, content=BODY, headers={"content-type": "application/json"})
        assert r.status_code == 403 and r.json()["refused_by"] == "gateway"
        # Straight to the agent's own port, even correctly signed for it: refused by the agent.
        direct = running.direct_urls["J6"]
        r = http.post(direct, content=BODY, headers={**_signed_headers(running.keys, "J2", time.time(), path="/mcp"),
                                                       "content-type": "application/json"})
        assert r.status_code == 403 and r.json()["refused_by"] == "agent"
```

### `tests/test_approval_trace.py`

```python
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
```

### `tests/test_ui.py`

```python
"""Smoke test of the UI's JSON API, driving a real stdio connection."""

from __future__ import annotations

from collections.abc import Iterator

import httpx2
import pytest

from tests.conftest import start_process, stop_process
from workbench.netutil import find_free_port, is_loopback


@pytest.fixture(scope="module")
def ui_url() -> Iterator[str]:
    port = find_free_port()
    proc = start_process(["-m", "workbench", "--no-browser", "--port", str(port)], port)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        stop_process(proc)


def test_ui_page_and_api(ui_url: str) -> None:
    with httpx2.Client(base_url=ui_url, timeout=30) as http:
        page = http.get("/")
        assert page.status_code == 200
        assert "MCP Workbench" in page.text
        assert "https://" not in page.text  # no remote assets

        connected = http.post("/api/connect", json={"transport": "stdio"}).json()
        assert connected["connected"] is True
        assert connected["protocol_version"] == "2026-07-28"
        assert [t["name"] for t in connected["tools"]] == ["define_mcp_term", "server_status"]

        called = http.post("/api/call", json={"name": "define_mcp_term", "arguments": {"term": "host"}}).json()
        assert called["result"]["structuredContent"]["term"] == "Host"

        trace = http.get("/api/trace", params={"since": 0}).json()["records"]
        assert {r["direction"] for r in trace} == {"client->server", "server->client"}

        export = http.get("/api/trace/export")
        assert export.status_code == 200 and export.text.count("\n") == len(trace)

        http.post("/api/disconnect", json={})


def test_ui_rejects_foreign_host_and_non_json(ui_url: str) -> None:
    with httpx2.Client(base_url=ui_url, timeout=10) as http:
        assert http.get("/api/status", headers={"Host": "attacker.example"}).status_code == 400
        assert http.post("/api/server/start", content=b"port=1", headers={"Content-Type": "text/plain"}).status_code == 400


@pytest.mark.parametrize(("host", "expected"), [("127.0.0.1", True), ("localhost", True), ("::1", True), ("0.0.0.0", False), ("10.1.2.3", False)])
def test_is_loopback(host: str, expected: bool) -> None:
    assert is_loopback(host) is expected
```

<!-- END:TESTS -->

---

## 8. Appendix: full source of every file

Each file is shown in full. Paths are relative to the project root.

<!-- BEGIN:APPENDIX -->

### `.gitignore`

```text
# Virtual environments
.venv/
venv/

# Python caches and build output
__pycache__/
*.py[cod]
*.egg-info/
build/
dist/
.pytest_cache/
.mypy_cache/
.ruff_cache/

# Recorded protocol traces (may contain whatever you typed into tools)
traces/

# Local secrets, never commit
.env
*.pem
*.key

# Editors / OS
.vscode/
.idea/
.DS_Store
Thumbs.db
```

### `pyproject.toml`

```toml
[build-system]
requires = ["setuptools>=69"]
build-backend = "setuptools.build_meta"

[project]
name = "mcp-workbench"
version = "0.1.0"
description = "A minimalist, air-gap friendly workbench for learning MCP by watching the protocol traffic."
readme = "README.md"
requires-python = ">=3.12"
license = { text = "MIT" }
# The ONLY runtime dependency is the official MCP Python SDK (v2 line).
# It already brings Starlette, Uvicorn, httpx2, anyio and pydantic, which the
# UI and trace modules reuse instead of adding new packages.
dependencies = [
    "mcp==2.4.0",
]

[project.optional-dependencies]
# Model-driven scenario runs (slice 3). Install the one your enterprise endpoint
# speaks; neither is needed for anything else. See README "Model-driven runs".
anthropic = ["anthropic==2.23.0"]
openai = ["openai==3.74.1"]
llm = ["anthropic==2.23.0", "openai==3.74.1"]
# Test and documentation tooling. Never needed to run the workbench itself.
dev = [
    "pytest==9.2.0",
    "python-docx==1.2.0",
    "fpdf2==2.9.0",
]

[project.scripts]
mcp-workbench = "workbench.ui.app:main"

[tool.setuptools.packages.find]
include = ["workbench*"]

[tool.setuptools.package-data]
"workbench.server" = ["*.json"]
"workbench.ui" = ["static/*"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra"
```

### `requirements.lock`

```text
# MCP Workbench - exact runtime pins (Python 3.12, Windows and Linux).
# Generated from a clean venv with: python -m pip install mcp==2.4.0
# The enclave package mirror must carry exactly these versions.
# Install:  python -m pip install -r requirements.lock
annotated-types==0.8.0
anyio==4.16.0
attrs==26.1.0
cffi==2.1.1
click==8.5.1
cryptography==51.0.1
h11==0.16.0
httpcore2==2.18.1
httpx2==2.18.1
idna==3.22
jsonschema-specifications==2025.9.1
jsonschema==4.26.0
mcp-types==2.4.0
mcp==2.4.0
opentelemetry-api==1.46.2
pycparser==3.12
pydantic==2.14.4
pydantic_core==2.50.5
PyJWT==2.15.1
python-multipart==0.0.37
referencing==0.37.0
rpds-py==2026.9.1
sse-starlette==4.0.1
starlette==1.11.2
truststore==0.10.5
typing-inspection==0.4.5
typing_extensions==4.16.0
uvicorn==0.58.0
```

### `requirements-dev.lock`

```text
# MCP Workbench - exact pins for tests and hand-off document tooling.
# Not needed to run the workbench. Install after (or instead of) requirements.lock:
#   python -m pip install -r requirements-dev.lock
-r requirements.lock
colorama==0.4.6 ; sys_platform == "win32"
fonttools==4.69.1
fpdf2==2.9.0
iniconfig==2.3.1
lxml==6.2.1
packaging==26.4
pillow==13.0.0
pluggy==1.7.0
Pygments==2.21.0
pytest==9.2.0
python-docx==1.2.0
```

### `requirements-llm.lock`

```text
# MCP Workbench - exact pins for model-driven scenario runs (slice 3). Optional.
# Not needed for the workbench, the scripted scenario, or the scripted model provider.
# Generated from a clean venv: requirements.lock, then anthropic==2.23.0 and openai==3.74.1.
# Both SDKs reuse httpx2, anyio and pydantic from the mcp install; these are the only additions.
# Install:  python -m pip install -r requirements-llm.lock
-r requirements.lock
anthropic==2.23.0
docstring_parser==0.18.0
jiter==0.21.0
openai==3.74.1
sniffio==1.3.1
```

### `workbench/__init__.py`

```python
"""MCP Workbench: build, test and *watch* Model Context Protocol traffic.

The package is split the same way MCP itself is split:

* ``workbench.server`` - an MCP **server** exposing two tools.
* ``workbench.client`` - an MCP **client** that connects over stdio or HTTP.
* ``workbench.trace``  - a wiretap that records every JSON-RPC message.
* ``workbench.ui``     - a small web **host** that drives the client.
"""

__version__ = "0.1.0"

#: The MCP specification revision this build targets. Every modern (2026-era)
#: request carries this value, both in ``_meta`` and, over HTTP, in the
#: ``MCP-Protocol-Version`` header.
PROTOCOL_VERSION = "2026-07-28"

#: Default network locations. Loopback only, so nothing is exposed to the LAN
#: unless you explicitly ask for it.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_SERVER_PORT = 8765
DEFAULT_UI_PORT = 8700
DEFAULT_MCP_PATH = "/mcp"
```

### `workbench/__main__.py`

```python
"""``python -m workbench`` starts the web UI at http://127.0.0.1:8700."""

from workbench.ui.app import main

if __name__ == "__main__":
    main()
```

### `workbench/netutil.py`

```python
"""Small networking helpers shared by the server, the UI and the tests."""

from __future__ import annotations

import ipaddress
import socket
import sys


def is_loopback(host: str) -> bool:
    """Return True if ``host`` only accepts connections from this machine.

    ``localhost`` and any address in 127.0.0.0/8 or ``::1`` count as loopback.
    Anything else (``0.0.0.0``, a LAN IP, a hostname) is reachable by other
    machines, which matters because week 1 has no authentication.
    """
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def warn_if_exposed(host: str, what: str) -> None:
    """Print a loud warning to **stderr** when binding to a non-loopback address.

    stderr, never stdout: on the stdio transport stdout belongs to the
    protocol, and a stray line there would corrupt the JSON-RPC stream.
    """
    if not is_loopback(host):
        bar = "!" * 72
        print(
            f"{bar}\n"
            f"WARNING: {what} is listening on {host}, which other machines can reach.\n"
            "MCP Workbench week 1 has NO authentication: anyone who can reach this\n"
            "address can call its tools. Bind to 127.0.0.1 unless you are on a\n"
            f"trusted, isolated network.\n{bar}",
            file=sys.stderr,
            flush=True,
        )


def find_free_port(host: str = "127.0.0.1") -> int:
    """Ask the OS for a currently unused TCP port (used by tests and the UI)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def find_free_ports(count: int, host: str = "127.0.0.1") -> list[int]:
    """``count`` different unused ports. All sockets stay open until every port
    is chosen, so the OS cannot hand out the same port twice (calling
    ``find_free_port`` in a loop can)."""
    socks = [socket.socket(socket.AF_INET, socket.SOCK_STREAM) for _ in range(count)]
    try:
        for sock in socks:
            sock.bind((host, 0))
        return [int(sock.getsockname()[1]) for sock in socks]
    finally:
        for sock in socks:
            sock.close()


def port_is_open(host: str, port: int, timeout: float = 0.2) -> bool:
    """Return True if something is accepting TCP connections on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False
```

### `workbench/server/__init__.py`

```python
"""MCP server side of the workbench: a glossary tool (define_mcp_term) and a
transport-lifecycle tool (server_status)."""

from workbench.server.app import build_server

__all__ = ["build_server"]
```

### `workbench/server/__main__.py`

```python
"""Command line entry point: ``python -m workbench.server``.

The same server object is served over either standard transport. Choosing
the transport is a command-line flag, never a code change:

    python -m workbench.server --transport stdio
    python -m workbench.server --transport http --host 127.0.0.1 --port 8765

On stdio this process is normally *launched by a client*; it then talks
JSON-RPC over its own stdin/stdout. Do not print anything to stdout here.
"""

from __future__ import annotations

import argparse
import sys

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH, DEFAULT_SERVER_PORT
from workbench.netutil import warn_if_exposed
from workbench.server.app import build_server


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m workbench.server",
        description="Run the MCP Workbench glossary server.",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="stdio: speak MCP over stdin/stdout (the client launches us). "
        "http: serve Streamable HTTP on --host/--port.",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"HTTP bind address (default {DEFAULT_HOST}).")
    parser.add_argument("--port", type=int, default=DEFAULT_SERVER_PORT, help=f"HTTP port (default {DEFAULT_SERVER_PORT}).")
    parser.add_argument("--path", default=DEFAULT_MCP_PATH, help=f"HTTP endpoint path (default {DEFAULT_MCP_PATH}).")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    # The transport label is what server_status reports back to clients.
    server = build_server(transport=args.transport)

    if args.transport == "stdio":
        # Blocks until the client closes our stdin.
        server.run(transport="stdio")
        return

    warn_if_exposed(args.host, "The MCP server")
    print(
        f"MCP Workbench server: Streamable HTTP on http://{args.host}:{args.port}{args.path}",
        file=sys.stderr,
        flush=True,
    )
    # host/port/path are transport options, so they go to run(), not MCPServer().
    # On a loopback host the SDK also turns on DNS-rebinding protection.
    server.run(
        transport="streamable-http",
        host=args.host,
        port=args.port,
        streamable_http_path=args.path,
    )


if __name__ == "__main__":
    main()
```

### `workbench/server/app.py`

```python
"""The MCP server: two tools, ``define_mcp_term`` and ``server_status``.

MCP concepts demonstrated here
------------------------------
* ``MCPServer`` (v2's name for v1's ``FastMCP``) is the high-level server.
  You describe *what* the server is; ``run()`` decides *how* it is served.
* ``@mcp.tool()`` turns a typed Python function into an MCP **tool**. The SDK
  derives the tool's ``inputSchema`` from the type hints and its
  ``outputSchema`` from the return type, so we never write JSON Schema or
  JSON-RPC by hand.
* The function's **name and docstring become what the model reads** in
  ``tools/list``. Models choose tools from those words, so they are written
  for an LLM: what it does, when to use it, what comes back.
* Raising ``ToolError`` produces a tool result with ``isError: true`` whose
  text the model can read and act on (for example, retry with a suggestion).
  That is different from a JSON-RPC error, which means the *request* failed.
* ``server_status`` is identical code on every transport, yet its answers differ:
  over stdio each connection gets a fresh process, over HTTP every client shares
  one. See ``workbench/server/status.py``.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from workbench import PROTOCOL_VERSION, __version__
from workbench.server.glossary import UnknownTermError, default_glossary
from workbench.server.status import ProcessStatus

SERVER_NAME = "mcp-workbench-glossary"

INSTRUCTIONS = (
    "This server explains Model Context Protocol (MCP) vocabulary. "
    "Call define_mcp_term whenever a user asks what an MCP term, method, "
    "header or field means, instead of answering from memory. "
    "Call server_status to see which transport this server runs on and how long "
    "its process has lived."
)


# What the model reads in tools/list. Written for an LLM: what the tool does,
# when to choose it, what it returns and how to recover from an error.
TOOL_DESCRIPTION = (
    "Define a Model Context Protocol (MCP) term in plain language. "
    "Use this when the user asks what an MCP concept, JSON-RPC method, HTTP header "
    "or message field means, for example 'what is tools/call?', 'explain the Mcp-Name "
    "header' or 'what does _meta carry?'. Definitions follow MCP specification "
    "revision 2026-07-28. Returns the canonical term, its category, a definition, the "
    "spec section and related terms. If the term is unknown, the error lists the "
    "closest known terms: retry with one of those."
)


STATUS_DESCRIPTION = (
    "Report facts about this MCP server's own process: the transport it is served "
    "over (stdio or http), its process ID, when it started, its uptime and how many "
    "tool calls it has served, plus a sentence explaining that transport's "
    "lifecycle. Use this when the user asks how stdio and Streamable HTTP differ, "
    "whether the server was restarted, or whether several clients share one server. "
    "Takes no arguments. Calling it counts as a tool call."
)


class ServerStatus(BaseModel):
    """Structured result of ``server_status`` (becomes the tool's outputSchema)."""

    transport: str = Field(description="Transport this process serves: stdio, http or in-memory.")
    process_id: int = Field(description="Operating-system process ID of the server.")
    started_at: str = Field(description="When this server process started (ISO 8601, UTC).")
    uptime_seconds: float = Field(description="Seconds since this server process started.")
    tool_calls_served: int = Field(
        description="Tool calls this process has served so far, including this one, from every client."
    )
    lifecycle: str = Field(description="What the transport means for who owns this process and how long it lives.")


class TermDefinition(BaseModel):
    """Structured result of ``define_mcp_term`` (becomes the tool's outputSchema)."""

    term: str = Field(description="Canonical name of the term.")
    category: str = Field(
        description="Kind of term: architecture, primitive, transport, protocol, method, field or header."
    )
    definition: str = Field(description="Plain-language definition.")
    spec_reference: str = Field(description="Specification section that defines the term.")
    see_also: list[str] = Field(description="Related terms that can also be looked up.")


def build_server(transport: str = "in-memory") -> MCPServer:
    """Create the MCP server object.

    The tools are transport-neutral: no host or port here. ``transport`` is only
    a label that ``server_status`` reports; ``python -m workbench.server`` passes
    the value of its ``--transport`` flag.
    """
    mcp = MCPServer(
        SERVER_NAME,
        title="MCP Workbench glossary",
        version=__version__,
        instructions=INSTRUCTIONS,
        # The SDK configures the root logger at this level. Logs go to stderr,
        # which is safe on stdio (stdout is reserved for protocol messages).
        log_level="WARNING",
    )

    glossary = default_glossary()
    # One per process: over HTTP every client shares it, over stdio each
    # connection launches a new process and therefore gets a new one.
    status = ProcessStatus(transport)

    @mcp.tool(
        title="Define an MCP term",
        description=TOOL_DESCRIPTION,
        # Hints for hosts: this tool only reads local data and has no side effects.
        annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False),
    )
    def define_mcp_term(
        term: Annotated[
            str,
            Field(
                description=(
                    "The MCP term to define, as the user wrote it. Case, spaces and "
                    "hyphens are ignored. Examples: 'tools/call', 'Streamable HTTP', "
                    "'_meta', 'Mcp-Name', 'host'."
                ),
                min_length=1,
                max_length=100,
                # JSON Schema "examples": shown to models and used by the UI to pre-fill.
                examples=["tools/call", "Streamable HTTP", "_meta"],
            ),
        ],
    ) -> TermDefinition:
        """Look up ``term`` in the glossary (the model reads TOOL_DESCRIPTION, not this)."""
        status.count_call()
        try:
            entry = glossary.lookup(term)
        except UnknownTermError as exc:
            # ToolError -> CallToolResult(isError=True) with this text as content.
            raise ToolError(str(exc)) from exc
        return TermDefinition(
            term=entry.term,
            category=entry.category,
            definition=entry.definition,
            spec_reference=f"MCP specification {PROTOCOL_VERSION}, {entry.spec_section}",
            see_also=list(entry.see_also),
        )

    @mcp.tool(
        title="Show server process status",
        description=STATUS_DESCRIPTION,
        # Not idempotent: every call raises tool_calls_served. Reads nothing outside the process.
        annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=False, open_world_hint=False),
    )
    def server_status() -> ServerStatus:
        """Report this process's transport, identity and call count."""
        calls = status.count_call()
        return ServerStatus(
            transport=status.transport,
            process_id=status.process_id,
            started_at=status.started_at.isoformat(timespec="seconds"),
            uptime_seconds=status.uptime_seconds,
            tool_calls_served=calls,
            lifecycle=status.lifecycle,
        )

    return mcp
```

### `workbench/server/glossary.py`

```python
"""The glossary behind the ``define_mcp_term`` tool.

This module is deliberately plain Python with no MCP imports. Keeping the
*business logic* separate from the *protocol plumbing* is good practice for
any MCP server: you can unit test it directly, and the server module only has
to translate between MCP and these functions.

Glossary JSON schema (``glossary.json``)::

    {
      "schema_version": 1,
      "spec_revision": "2026-07-28",
      "terms": [
        {
          "term": "tools/call",            # canonical display name
          "aliases": ["call tool"],         # other spellings that should match
          "category": "method",             # architecture|primitive|transport|protocol|method|field|header
          "definition": "Plain-language definition.",
          "spec_section": "server/tools",   # path under /specification/2026-07-28/
          "see_also": ["Tool", "tools/list"]
        }
      ]
    }
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

GLOSSARY_PATH = Path(__file__).with_name("glossary.json")


@dataclass(frozen=True)
class GlossaryEntry:
    """One defined term, exactly as stored in ``glossary.json``."""

    term: str
    aliases: tuple[str, ...]
    category: str
    definition: str
    spec_section: str
    see_also: tuple[str, ...]


class UnknownTermError(LookupError):
    """Raised when a term is not in the glossary. Carries close matches."""

    def __init__(self, term: str, suggestions: list[str]) -> None:
        self.term = term
        self.suggestions = suggestions
        if suggestions:
            hint = "Did you mean: " + ", ".join(repr(s) for s in suggestions) + "?"
        else:
            hint = "Try a core MCP term such as 'tool', 'tools/call', 'stdio' or '_meta'."
        super().__init__(f"Unknown MCP term {term!r}. {hint}")


def normalize(text: str) -> str:
    """Fold a user-typed term into a lookup key.

    Case, surrounding quotes/backticks, and the difference between spaces,
    hyphens and underscores are ignored, so ``"Streamable-HTTP"``,
    ``"streamable http"`` and ``"`_meta`"`` all find their entries.
    """
    text = text.strip().strip("`'\"").lower()
    return re.sub(r"[\s\-_]+", " ", text).strip()


class Glossary:
    """An in-memory, case-insensitive index over the glossary entries."""

    def __init__(self, entries: list[GlossaryEntry], spec_revision: str) -> None:
        self.entries = entries
        self.spec_revision = spec_revision
        # Map every normalised spelling (name and aliases) to its entry.
        self._index: dict[str, GlossaryEntry] = {}
        for entry in entries:
            for spelling in (entry.term, *entry.aliases):
                self._index[normalize(spelling)] = entry

    @classmethod
    def load(cls, path: Path = GLOSSARY_PATH) -> "Glossary":
        """Read and validate ``glossary.json``."""
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = [
            GlossaryEntry(
                term=item["term"],
                aliases=tuple(item.get("aliases", [])),
                category=item["category"],
                definition=item["definition"],
                spec_section=item["spec_section"],
                see_also=tuple(item.get("see_also", [])),
            )
            for item in data["terms"]
        ]
        return cls(entries, data["spec_revision"])

    @property
    def terms(self) -> list[str]:
        """Canonical names of every term, in file order."""
        return [entry.term for entry in self.entries]

    def lookup(self, term: str) -> GlossaryEntry:
        """Return the entry for ``term`` or raise :class:`UnknownTermError`."""
        key = normalize(term)
        if key in self._index:
            return self._index[key]
        raise UnknownTermError(term, self.suggest(term))

    def suggest(self, term: str, limit: int = 3) -> list[str]:
        """Return up to ``limit`` canonical term names that look like ``term``.

        Two strategies, merged in order: fuzzy similarity (catches typos such
        as ``"tool/call"``) and substring containment (catches partial words
        such as ``"protocol"``).
        """
        key = normalize(term)
        if not key:
            return []
        found: list[str] = []
        for match in difflib.get_close_matches(key, self._index.keys(), n=limit * 2, cutoff=0.6):
            found.append(self._index[match].term)
        for spelling, entry in self._index.items():
            if len(key) >= 3 and (key in spelling or spelling in key):
                found.append(entry.term)
        # De-duplicate while keeping order.
        unique = list(dict.fromkeys(found))
        return unique[:limit]


@lru_cache(maxsize=1)
def default_glossary() -> Glossary:
    """The glossary shipped with the package, loaded once per process."""
    return Glossary.load()
```

### `workbench/server/glossary.json`

```json
{
  "schema_version": 1,
  "spec_revision": "2026-07-28",
  "terms": [
    {
      "term": "Host",
      "aliases": ["host application", "mcp host"],
      "category": "architecture",
      "definition": "The application the user actually runs, such as an IDE, a chat app or this workbench's web UI. The host creates and manages one or more MCP clients, decides which servers they may connect to, enforces consent and security policy, and is the part that talks to the LLM.",
      "spec_section": "architecture",
      "see_also": ["Client", "Server"]
    },
    {
      "term": "Client",
      "aliases": ["mcp client"],
      "category": "architecture",
      "definition": "The connector inside a host that talks to exactly one MCP server. It sends requests (such as tools/list and tools/call), attaches the protocol version and its capabilities to every request, and routes the server's responses and notifications back to the host.",
      "spec_section": "architecture",
      "see_also": ["Host", "Server", "Capabilities"]
    },
    {
      "term": "Server",
      "aliases": ["mcp server"],
      "category": "architecture",
      "definition": "A program that offers context and actions to a model through MCP primitives: tools, resources and prompts. It answers client requests and never sends requests of its own; if it needs more input it returns an InputRequiredResult instead.",
      "spec_section": "architecture",
      "see_also": ["Tool", "Resource", "Prompt", "Multi round-trip request"]
    },
    {
      "term": "Tool",
      "aliases": ["tools", "mcp tool"],
      "category": "primitive",
      "definition": "A function a server exposes so the model can take an action or fetch information, for example define_mcp_term. Each tool has a unique name, a description the model reads to decide when to use it, and an inputSchema describing its arguments. Tools are model-controlled: the model chooses to call them, ideally with a human able to approve.",
      "spec_section": "server/tools",
      "see_also": ["tools/list", "tools/call", "inputSchema"]
    },
    {
      "term": "Resource",
      "aliases": ["resources", "mcp resource"],
      "category": "primitive",
      "definition": "Read-only data a server makes available, identified by a URI (for example file:///notes/todo.md). Resources are application-controlled: the host decides which ones to read and give to the model, using resources/list and resources/read.",
      "spec_section": "server/resources",
      "see_also": ["Tool", "Prompt"]
    },
    {
      "term": "Prompt",
      "aliases": ["prompts", "prompt template"],
      "category": "primitive",
      "definition": "A reusable, parameterised message template a server offers, such as 'summarise this file'. Prompts are user-controlled: the user picks one (often as a slash command), the client fetches it with prompts/get, and the resulting messages go to the model.",
      "spec_section": "server/prompts",
      "see_also": ["Tool", "Resource"]
    },
    {
      "term": "Transport",
      "aliases": ["transports"],
      "category": "transport",
      "definition": "The channel that carries MCP's JSON-RPC messages between client and server. The specification defines two standard transports, stdio and Streamable HTTP; the messages themselves are identical on both, only the delivery differs.",
      "spec_section": "basic/transports",
      "see_also": ["stdio", "Streamable HTTP", "JSON-RPC"]
    },
    {
      "term": "stdio",
      "aliases": ["standard io", "standard input output", "stdio transport"],
      "category": "transport",
      "definition": "The local transport: the client launches the server as a subprocess, writes JSON-RPC messages to its stdin and reads them from its stdout, one message per line with no embedded newlines. The server may log to stderr but must never write anything other than MCP messages to stdout.",
      "spec_section": "basic/transports/stdio",
      "see_also": ["Transport", "Streamable HTTP"]
    },
    {
      "term": "Streamable HTTP",
      "aliases": ["http transport", "streamable http transport", "streamable-http"],
      "category": "transport",
      "definition": "The network transport: the server exposes one HTTP endpoint (commonly /mcp) and the client POSTs each JSON-RPC message to it. The server answers with either a single JSON body or a Server-Sent Events stream. At 2026-07-28 every POST carries the MCP-Protocol-Version, Mcp-Method and (for named calls) Mcp-Name headers, and there is no session id.",
      "spec_section": "basic/transports/streamable-http",
      "see_also": ["Transport", "MCP-Protocol-Version", "Mcp-Method", "Mcp-Name"]
    },
    {
      "term": "JSON-RPC",
      "aliases": ["json rpc", "jsonrpc", "json-rpc 2.0"],
      "category": "protocol",
      "definition": "The message format MCP is built on (JSON-RPC 2.0). There are three shapes: a request has an id, a method and params and expects a reply; a response carries the same id plus either a result or an error; a notification has a method but no id and gets no reply.",
      "spec_section": "basic",
      "see_also": ["Notification", "resultType"]
    },
    {
      "term": "tools/list",
      "aliases": ["list tools", "tools list"],
      "category": "method",
      "definition": "The request a client sends to discover which tools a server offers. The result is a list of tool definitions, each with a name, description and inputSchema, which is exactly what a host hands to the model. Servers should return tools in a deterministic order, and the result carries ttlMs and cacheScope caching hints.",
      "spec_section": "server/tools",
      "see_also": ["Tool", "tools/call", "inputSchema"]
    },
    {
      "term": "tools/call",
      "aliases": ["call tool", "tools call"],
      "category": "method",
      "definition": "The request a client sends to run one tool. Its params carry the tool's name and an arguments object that should match the tool's inputSchema. The result holds content blocks for the model, optional structuredContent for code, and isError when the tool itself failed.",
      "spec_section": "server/tools",
      "see_also": ["Tool", "tools/list", "structuredContent", "isError"]
    },
    {
      "term": "inputSchema",
      "aliases": ["input schema", "input_schema"],
      "category": "field",
      "definition": "A JSON Schema object attached to every tool that describes the arguments it accepts: their names, types, which are required, and their descriptions. Models use it to produce valid arguments and UIs use it to build forms. Its top level must be of type object; any JSON Schema 2020-12 keyword is allowed.",
      "spec_section": "server/tools",
      "see_also": ["Tool", "tools/call", "outputSchema"]
    },
    {
      "term": "outputSchema",
      "aliases": ["output schema", "output_schema"],
      "category": "field",
      "definition": "An optional JSON Schema on a tool that describes the shape of its structuredContent. When a tool declares one, its results must conform to it, so client code can rely on the fields being there.",
      "spec_section": "server/tools",
      "see_also": ["structuredContent", "inputSchema"]
    },
    {
      "term": "structuredContent",
      "aliases": ["structured content", "structured_content", "structured output"],
      "category": "field",
      "definition": "The machine-readable half of a tool result: a JSON value matching the tool's outputSchema, meant for application code. It sits alongside content, the human- and model-readable blocks, which usually carry the same information as text.",
      "spec_section": "server/tools",
      "see_also": ["outputSchema", "tools/call"]
    },
    {
      "term": "isError",
      "aliases": ["is error", "is_error", "tool error"],
      "category": "field",
      "definition": "A boolean on a tool result that is true when the tool ran but failed, for example because the input was invalid. The error text is returned as ordinary content so the model can read it and try again. It is different from a JSON-RPC error, which means the request itself could not be processed.",
      "spec_section": "server/tools",
      "see_also": ["tools/call", "JSON-RPC"]
    },
    {
      "term": "MCP-Protocol-Version",
      "aliases": ["protocol version header", "mcp protocol version"],
      "category": "header",
      "definition": "An HTTP header every Streamable HTTP POST must carry, such as MCP-Protocol-Version: 2026-07-28. Its value must equal the io.modelcontextprotocol/protocolVersion key in the request's _meta; if they differ the server rejects the request with 400 Bad Request and a HeaderMismatch error.",
      "spec_section": "basic/transports/streamable-http",
      "see_also": ["Protocol version", "_meta", "Mcp-Method"]
    },
    {
      "term": "Mcp-Method",
      "aliases": ["mcp method", "mcp-method header"],
      "category": "header",
      "definition": "A required HTTP header on every Streamable HTTP request that repeats the JSON-RPC method, for example Mcp-Method: tools/call. It lets gateways, load balancers and rate limiters route or filter MCP traffic without parsing the JSON body. The server checks that it matches the body.",
      "spec_section": "basic/transports/streamable-http",
      "see_also": ["Mcp-Name", "MCP-Protocol-Version"]
    },
    {
      "term": "Mcp-Name",
      "aliases": ["mcp name", "mcp-name header"],
      "category": "header",
      "definition": "A required HTTP header on tools/call, prompts/get and resources/read requests that repeats params.name (or params.uri for resources), for example Mcp-Name: define_mcp_term. Like Mcp-Method it lets infrastructure route on headers alone; values that are not plain ASCII are Base64-encoded.",
      "spec_section": "basic/transports/streamable-http",
      "see_also": ["Mcp-Method", "tools/call"]
    },
    {
      "term": "_meta",
      "aliases": ["meta", "metadata"],
      "category": "field",
      "definition": "A reserved object inside params or result for metadata about the message rather than its content. At 2026-07-28 every request's _meta carries io.modelcontextprotocol/protocolVersion and io.modelcontextprotocol/clientCapabilities (and usually clientInfo), and servers put io.modelcontextprotocol/serverInfo in each result's _meta. Keys in the io.modelcontextprotocol/ namespace are reserved by the spec.",
      "spec_section": "basic",
      "see_also": ["Stateless core", "Protocol version", "Capabilities"]
    },
    {
      "term": "resultType",
      "aliases": ["result type", "result_type"],
      "category": "field",
      "definition": "A required field on every result at 2026-07-28 saying what kind of result it is: \"complete\" for a normal, final answer, or \"input_required\" when the server needs more information first (a multi round-trip request). Clients treat a missing resultType from an older server as \"complete\".",
      "spec_section": "basic",
      "see_also": ["Multi round-trip request", "JSON-RPC"]
    },
    {
      "term": "Stateless core",
      "aliases": ["stateless", "statelessness", "stateless protocol"],
      "category": "protocol",
      "definition": "The 2026-07-28 design in which every request is self-contained: there is no initialize handshake and no Mcp-Session-Id, and each request carries its own protocol version and client capabilities in _meta. Any server replica can answer any request; servers that need state across calls hand out explicit handles as ordinary tool arguments.",
      "spec_section": "basic",
      "see_also": ["_meta", "server/discover", "Protocol version"]
    },
    {
      "term": "server/discover",
      "aliases": ["discover", "server discover", "discovery"],
      "category": "method",
      "definition": "The request a client can send first to learn what a server supports: its supportedVersions, capabilities, optional instructions, and its identity in _meta. Servers must implement it. It replaces the old initialize handshake as a plain, cacheable request, and on stdio it doubles as a probe to detect older servers.",
      "spec_section": "server/discover",
      "see_also": ["Protocol version", "Capabilities", "Stateless core"]
    },
    {
      "term": "Capabilities",
      "aliases": ["capability", "server capabilities", "client capabilities"],
      "category": "protocol",
      "definition": "Declarations of which optional protocol features each side supports, for example a server advertising tools or resources. Servers report theirs in the server/discover result; clients send theirs on every request in _meta under io.modelcontextprotocol/clientCapabilities.",
      "spec_section": "basic",
      "see_also": ["server/discover", "_meta"]
    },
    {
      "term": "Protocol version",
      "aliases": ["version negotiation", "protocol revision", "spec version"],
      "category": "protocol",
      "definition": "A date string naming the specification revision a message follows, such as 2026-07-28. The client picks a version the server supports (server/discover lists them) and sends it on every request; a server that does not support it replies with an UnsupportedProtocolVersion error listing the versions it does support.",
      "spec_section": "basic/versioning",
      "see_also": ["MCP-Protocol-Version", "server/discover"]
    },
    {
      "term": "Notification",
      "aliases": ["notifications"],
      "category": "protocol",
      "definition": "A one-way JSON-RPC message with a method but no id, so no reply is expected. Examples are notifications/progress during a long tool call and notifications/tools/list_changed delivered on a subscriptions/listen stream.",
      "spec_section": "basic",
      "see_also": ["JSON-RPC"]
    },
    {
      "term": "Multi round-trip request",
      "aliases": ["mrtr", "inputrequiredresult", "input required", "input_required"],
      "category": "protocol",
      "definition": "The 2026-07-28 pattern for a server that needs something from the client mid-call, such as a user's answer. Instead of sending its own request, the server returns an InputRequiredResult (resultType \"input_required\") listing what it needs; the client gathers the answers and retries the original request with them attached.",
      "spec_section": "basic/patterns/mrtr",
      "see_also": ["resultType", "Server"]
    }
  ]
}
```

### `workbench/server/status.py`

```python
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
```

### `workbench/client/__init__.py`

```python
"""MCP client side of the workbench."""

from workbench.client.connection import LiveConnection, connect

__all__ = ["LiveConnection", "connect"]
```

### `workbench/client/__main__.py`

```python
"""Command line MCP client: ``python -m workbench.client``.

Examples (PowerShell or bash)::

    python -m workbench.client --transport stdio tools
    python -m workbench.client --transport stdio call define_mcp_term "{\\"term\\": \\"tools/call\\"}"
    python -m workbench.client --transport http --url http://127.0.0.1:8765/mcp call define_mcp_term --term host
    python -m workbench.client --transport stdio --trace call define_mcp_term --term _meta

With ``--trace`` every protocol message is printed as it crosses the wire.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import anyio

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH, DEFAULT_SERVER_PORT
from workbench.client.connection import connect, result_to_dict, tool_to_dict
from workbench.trace import TraceRecord, TraceRecorder

DEFAULT_URL = f"http://{DEFAULT_HOST}:{DEFAULT_SERVER_PORT}{DEFAULT_MCP_PATH}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m workbench.client", description="Talk to an MCP server.")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--url", default=DEFAULT_URL, help=f"Server URL for --transport http (default {DEFAULT_URL}).")
    parser.add_argument("--trace", action="store_true", help="Print every protocol message.")
    parser.add_argument("--no-trace-file", action="store_true", help="Do not write traces/<timestamp>.jsonl.")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("info", help="Connect and show the negotiated protocol version (default).")
    sub.add_parser("tools", help="List the server's tools (tools/list).")
    call = sub.add_parser("call", help="Call a tool (tools/call).")
    call.add_argument("name", help="Tool name, e.g. define_mcp_term")
    call.add_argument("arguments", nargs="?", default=None, help="Arguments as a JSON object.")
    call.add_argument("--term", help="Shortcut for define_mcp_term: same as '{\"term\": TERM}'.")
    return parser.parse_args(argv)


def print_trace_line(record: TraceRecord) -> None:
    """One compact line per message, then the raw JSON indented underneath."""
    arrow = "-->" if record["direction"] == "client->server" else "<--"
    label = record["method"] or ""
    rid = f" id={record['id']}" if record["id"] is not None else ""
    http = record.get("http") or {}
    status = f" HTTP {http['status']}" if http.get("status") else ""
    headers = " ".join(f"{k}: {v}" for k, v in (http.get("mcp_headers") or {}).items())
    print(f"[{record['seq']:>3}] {arrow} {record['transport']:<5} {record['kind']:<12} {label}{rid}{status}", file=sys.stderr)
    if headers and record["direction"] == "client->server":
        print(f"      headers: {headers}", file=sys.stderr)
    if record.get("payload"):
        text = json.dumps(record["payload"], indent=2, ensure_ascii=False)
        print("      " + text.replace("\n", "\n      "), file=sys.stderr)
    if record.get("note"):
        print(f"      note: {record['note']}", file=sys.stderr)


async def run(args: argparse.Namespace) -> int:
    recorder = TraceRecorder(trace_dir=None) if args.no_trace_file else TraceRecorder()
    if args.trace:
        recorder.add_listener(print_trace_line)

    async with connect(args.transport, recorder, url=args.url) as client:
        info = client.server_info
        print(f"Connected over {args.transport}. Negotiated protocol version: {client.protocol_version}")
        if info is not None:
            print(f"Server: {info.name} {info.version}")

        command = args.command or "info"
        if command == "tools":
            result = await client.list_tools()
            print(json.dumps([tool_to_dict(t) for t in result.tools], indent=2, ensure_ascii=False))
        elif command == "call":
            arguments: dict[str, Any] = json.loads(args.arguments) if args.arguments else {}
            if args.term is not None:
                arguments["term"] = args.term
            result = await client.call_tool(args.name, arguments)
            print(json.dumps(result_to_dict(result), indent=2, ensure_ascii=False))
            if result.is_error:
                return 2

    if recorder.file_path is not None:
        print(f"Trace written to {recorder.file_path}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> None:
    sys.exit(anyio.run(run, parse_args(argv)))


if __name__ == "__main__":
    main()
```

### `workbench/client/connection.py`

```python
"""Connecting an MCP client to the workbench server over either transport.

MCP concepts demonstrated here
------------------------------
* ``mcp.Client`` is v2's first-class client. ``async with Client(target)``
  *is* the connection lifecycle: entering it connects and negotiates the
  protocol version; leaving it disconnects (and, on stdio, stops the server).
* With the default ``mode="auto"`` the client sends one ``server/discover``
  request. A 2026-07-28 server answers it, and from then on every request
  carries the protocol version in ``_meta`` (no ``initialize`` handshake, no
  session). Against an older server the SDK falls back to ``initialize``.
* ``client.protocol_version`` reports what was negotiated.
* ``list_tools()`` sends ``tools/list``; ``call_tool()`` sends ``tools/call``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import anyio

from mcp import Client, StdioServerParameters
from mcp.types import CallToolResult, Implementation, Tool

from workbench import __version__
from workbench.trace import TraceRecorder, traced_http, traced_stdio

TransportChoice = Literal["stdio", "http"]

#: Sent in every request's _meta as io.modelcontextprotocol/clientInfo, so the
#: server (and the trace) can tell who is calling. Optional in 2026-07-28.
CLIENT_INFO = Implementation(name="mcp-workbench-client", version=__version__)


def make_transport(
    transport: TransportChoice,
    recorder: TraceRecorder,
    *,
    url: str | None = None,
    stdio_params: StdioServerParameters | None = None,
    signer: Any = None,
) -> Any:
    """Return a traced SDK transport for ``Client``. Nothing connects until ``async with``."""
    if transport == "stdio":
        return traced_stdio(recorder, stdio_params)
    if transport == "http":
        if not url:
            raise ValueError("The http transport needs a URL, e.g. http://127.0.0.1:8765/mcp")
        return traced_http(recorder, url, signer)
    raise ValueError(f"Unknown transport {transport!r}; use 'stdio' or 'http'.")


@asynccontextmanager
async def connect(
    transport: TransportChoice,
    recorder: TraceRecorder,
    *,
    url: str | None = None,
    stdio_params: StdioServerParameters | None = None,
    read_timeout_seconds: float = 30.0,
    signer: Any = None,
) -> AsyncIterator[Client]:
    """Open a traced MCP connection and yield the connected ``Client``.

    ``signer`` (HTTP only) signs each request; see ``workbench.scenario.identity``.
    """
    target = make_transport(transport, recorder, url=url, stdio_params=stdio_params, signer=signer)
    async with Client(target, client_info=CLIENT_INFO, read_timeout_seconds=read_timeout_seconds) as client:
        yield client


def result_to_dict(result: CallToolResult) -> dict[str, Any]:
    """A tool result as wire-format JSON (camelCase, as a learner sees in the trace)."""
    return result.model_dump(by_alias=True, mode="json", exclude_none=True)


def tool_to_dict(tool: Tool) -> dict[str, Any]:
    """A tool definition as wire-format JSON."""
    return tool.model_dump(by_alias=True, mode="json", exclude_none=True)


@dataclass
class LiveConnection:
    """Keeps one ``Client`` open across many UI requests.

    ``async with Client(...)`` must be entered and exited by the *same* task
    (anyio cancel scopes require it). A web UI, however, handles each button
    press in a different task. So a dedicated background task owns the
    ``async with`` block and simply waits until it is told to close, while
    request handlers call ``client.list_tools()`` / ``call_tool()`` on the
    already-connected client.
    """

    transport: TransportChoice
    recorder: TraceRecorder
    url: str | None = None
    stdio_params: StdioServerParameters | None = None
    client: Client | None = None
    error: str | None = None
    _ready: anyio.Event = field(default_factory=anyio.Event)
    _close: anyio.Event = field(default_factory=anyio.Event)
    _done: anyio.Event = field(default_factory=anyio.Event)

    async def _run(self) -> None:
        try:
            async with connect(
                self.transport, self.recorder, url=self.url, stdio_params=self.stdio_params
            ) as client:
                self.client = client
                self._ready.set()
                await self._close.wait()
        except BaseException as exc:  # noqa: BLE001 - report any failure to the UI
            self.error = _describe(exc)
            if not isinstance(exc, Exception):
                raise
        finally:
            self.client = None
            self._ready.set()
            self._done.set()

    async def open(self, task_group: anyio.abc.TaskGroup, timeout: float = 20.0) -> Client:
        """Start the owner task and wait until the client is connected."""
        task_group.start_soon(self._run)
        with anyio.fail_after(timeout):
            await self._ready.wait()
        if self.client is None:
            raise ConnectionError(self.error or "Connection failed")
        return self.client

    async def close(self, timeout: float = 10.0) -> None:
        """Ask the owner task to leave ``async with Client`` and wait for it."""
        self._close.set()
        with anyio.move_on_after(timeout):
            await self._done.wait()


def _describe(exc: BaseException) -> str:
    """Flatten (possibly grouped) exceptions into one readable line."""
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(_describe(e) for e in exc.exceptions)
    return f"{type(exc).__name__}: {exc}"
```

### `workbench/trace/__init__.py`

```python
"""Protocol tracing: record every MCP message in both directions."""

from workbench.trace.recorder import TraceRecord, TraceRecorder
from workbench.trace.transport import stdio_server_parameters, traced_http, traced_stdio

__all__ = ["TraceRecord", "TraceRecorder", "stdio_server_parameters", "traced_http", "traced_stdio"]
```

### `workbench/trace/__main__.py`

```python
"""Check trace files for tampering (slice 4b).

    python -m workbench.trace verify traces/scenario/20261220T170311_123456Z
    python -m workbench.trace verify traces/scenario/<run>/HOST/<file>.jsonl

Each argument is a ``.jsonl`` file or a directory (searched recursively).
Prints OK or the first seq at which the hash chain breaks and why (edited,
removed, reordered). Exit status 0 when every file verifies, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from workbench.trace.chain import verify_file


def cmd_verify(args: argparse.Namespace) -> int:
    files: list[Path] = []
    for arg in args.paths:
        path = Path(arg)
        if path.is_dir():
            files += sorted(path.rglob("*.jsonl"))
        elif path.is_file():
            files.append(path)
        else:
            print(f"MISSING  {path}", file=sys.stderr)
            return 2
    if not files:
        print("No .jsonl files found.", file=sys.stderr)
        return 2
    failed = 0
    for path in files:
        verdict = verify_file(path)
        failed += not verdict.ok
        print(f"{'OK    ' if verdict.ok else 'FAILED'}  {path}  {verdict.describe()}")
    print(f"{len(files) - failed} of {len(files)} file(s) verified.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m workbench.trace", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify", help="Recompute the hash chain of trace files.")
    verify.add_argument("paths", nargs="+", help="JSONL files or directories.")
    verify.set_defaults(func=cmd_verify)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
```

### `workbench/trace/recorder.py`

```python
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
```

### `workbench/trace/chain.py`

```python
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
```

### `workbench/trace/transport.py`

```python
"""A wiretap for MCP transports.

How the hook works
------------------
In SDK v2 a *transport* is any async context manager that yields a
``(read_stream, write_stream)`` pair of ``SessionMessage`` streams, and
``mcp.Client`` accepts any such object. So we do not patch the SDK: we wrap
the SDK's own transport (``stdio_client`` or ``streamable_http_client``) in
another transport that sits between it and the ``Client``::

    Client  <->  [wiretap: record + forward]  <->  SDK transport  <->  server

Two small "pump" tasks forward messages in each direction and record a copy.
The SDK still builds and parses every JSON-RPC message; we only observe them.

Seeing HTTP headers
-------------------
The message streams carry JSON-RPC only, not HTTP details. Options to see
the status code and the ``MCP-Protocol-Version`` / ``Mcp-Method`` /
``Mcp-Name`` headers were:

1. A proxy server between client and server (heavy, a second hop).
2. Server-side Starlette middleware (only sees the server's view, and only
   for servers we run ourselves).
3. A custom ``httpx2`` transport class (works, but more code).
4. ``httpx2`` **event hooks** on an ``AsyncClient`` we pass to
   ``streamable_http_client(url, http_client=...)``. The SDK documents this
   way of customising its HTTP client, and the hooks see every request
   (method, URL, headers, JSON body) and every response (status, headers).

We use option 4, the simplest. For HTTP, outgoing messages are recorded
by the request hook (so the record has the exact headers sent), and incoming
messages are recorded by the read pump and enriched with the status and
headers the response hook saw for the same JSON-RPC id.
"""

from __future__ import annotations

import json
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TextIO

import anyio
import httpx2

from mcp import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.message import SessionMessage

from workbench.trace.recorder import TraceRecorder, TransportName, extract_mcp_headers

# The same timeouts the SDK uses for the client it builds itself: 30 s for
# connect/write/pool and 300 s for reads, because a response may stream.
HTTP_TIMEOUT = httpx2.Timeout(30.0, read=300.0)


def _to_json(message: SessionMessage) -> dict[str, Any]:
    """Serialise a SessionMessage exactly as it appears on the wire (camelCase)."""
    return message.message.model_dump(by_alias=True, mode="json", exclude_unset=True)


@asynccontextmanager
async def wiretap(
    inner: Any,
    recorder: TraceRecorder,
    transport: TransportName,
    *,
    record_outgoing: bool = True,
    http_correlator: "HttpCorrelator | None" = None,
) -> AsyncIterator[tuple[Any, Any]]:
    """Wrap an SDK transport and record every message that passes through.

    ``inner`` is the SDK transport (an async context manager yielding
    ``(read, write)``). We yield our own ``(read, write)`` pair to the Client.
    """
    async with inner as (server_read, server_write):
        # Streams the Client will use. Capacity 0 = hand-to-hand, no buffering,
        # so ordering in the trace matches ordering on the wire.
        to_server_send, to_server_recv = anyio.create_memory_object_stream[SessionMessage](0)
        to_client_send, to_client_recv = anyio.create_memory_object_stream[SessionMessage | Exception](0)

        async def pump_client_to_server() -> None:
            async with to_server_recv:
                async for message in to_server_recv:
                    if record_outgoing:
                        recorder.record(direction="client->server", transport=transport, payload=_to_json(message))
                    await server_write.send(message)

        async def pump_server_to_client() -> None:
            async with to_client_send:
                async for item in server_read:
                    if isinstance(item, Exception):
                        # Transports report broken streams as Exception items.
                        recorder.record(
                            direction="server->client",
                            transport=transport,
                            payload=None,
                            kind="transport-error",
                            note=f"{type(item).__name__}: {item}",
                        )
                    else:
                        payload = _to_json(item)
                        http = http_correlator.pop_response(payload.get("id")) if http_correlator else None
                        recorder.record(direction="server->client", transport=transport, payload=payload, http=http)
                    await to_client_send.send(item)

        async with anyio.create_task_group() as tg:
            tg.start_soon(pump_client_to_server)
            tg.start_soon(pump_server_to_client)
            try:
                yield to_client_recv, to_server_send
            finally:
                # Closing our write side lets the outgoing pump finish; the
                # inner transport then shuts down when its context exits.
                await to_server_send.aclose()
                tg.cancel_scope.cancel()


class HttpCorrelator:
    """httpx2 event hooks that capture HTTP details of each MCP POST.

    * ``on_request``  records the outgoing JSON-RPC message with its headers.
    * ``on_response`` remembers status + headers by JSON-RPC id, so the read
      pump can attach them to the matching incoming message. A response to a
      *notification* (HTTP 202, no body) has no JSON-RPC reply at all, so it
      is recorded directly as an ``http-ack`` record.
    """

    def __init__(self, recorder: TraceRecorder) -> None:
        self.recorder = recorder
        self._pending: dict[Any, dict[str, Any]] = {}

    @staticmethod
    def _body(request: httpx2.Request) -> dict[str, Any] | None:
        try:
            data = json.loads(request.content or b"null")
        except (ValueError, httpx2.RequestNotRead):
            return None
        return data if isinstance(data, dict) else None

    async def on_request(self, request: httpx2.Request) -> None:
        body = self._body(request)
        if body is None:
            return  # e.g. a DELETE that ends a legacy session: no JSON-RPC body.
        headers = dict(request.headers)
        self.recorder.record(
            direction="client->server",
            transport="http",
            payload=body,
            http={
                "method": request.method,
                "url": str(request.url),
                "status": None,
                "request_headers": _redact(headers),
                "response_headers": None,
                "mcp_headers": extract_mcp_headers(headers),
            },
        )

    async def on_response(self, response: httpx2.Response) -> None:
        request = response.request
        body = self._body(request)
        if body is None:
            return
        req_headers = dict(request.headers)
        http = {
            "method": request.method,
            "url": str(request.url),
            "status": response.status_code,
            "request_headers": _redact(req_headers),
            "response_headers": dict(response.headers),
            "mcp_headers": extract_mcp_headers(req_headers),
        }
        if "id" in body and "method" in body:
            # A request: its JSON-RPC reply will come through the read pump.
            self._pending[body["id"]] = http
        else:
            # A notification (or a client response): the server just acknowledges.
            self.recorder.record(
                direction="server->client",
                transport="http",
                payload=None,
                http=http,
                kind="http-ack",
                note=f"HTTP {response.status_code} acknowledgement of {body.get('method', 'message')}",
            )

    def pop_response(self, msg_id: Any) -> dict[str, Any] | None:
        if msg_id is None:
            return None
        return self._pending.pop(msg_id, None)


def _redact(headers: dict[str, str]) -> dict[str, str]:
    """Never write credentials into a trace file."""
    # The scenario's request signatures (slice 4a) are credentials too.
    secret = {"authorization", "cookie", "proxy-authorization",
              "x-workbench-signature", "x-workbench-gateway-signature"}
    return {k: ("<redacted>" if k.lower() in secret else v) for k, v in headers.items()}


# ---------------------------------------------------------------------------
# Ready-made traced transports
# ---------------------------------------------------------------------------


def stdio_server_parameters(
    module: str = "workbench.server",
    extra_args: list[str] | None = None,
) -> StdioServerParameters:
    """Describe how to launch our server as a stdio subprocess.

    ``sys.executable`` is the Python running *this* process (the venv's
    interpreter), so the child gets the same packages on Windows and Linux.
    The SDK passes the child only an allow-listed environment, so we add
    ``PYTHONIOENCODING`` (UTF-8 on Windows consoles) and ``PYTHONPATH`` (so
    the package imports even if it was not pip-installed).
    """
    project_root = Path(__file__).resolve().parents[2]
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", module, "--transport", "stdio", *(extra_args or [])],
        env={"PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(project_root)},
        cwd=str(project_root),
    )


@asynccontextmanager
async def traced_stdio(
    recorder: TraceRecorder,
    params: StdioServerParameters | None = None,
    errlog: TextIO = sys.stderr,
) -> AsyncIterator[tuple[Any, Any]]:
    """A stdio transport whose traffic is recorded. Pass the result to ``Client``."""
    inner = stdio_client(params or stdio_server_parameters(), errlog=errlog)
    async with wiretap(inner, recorder, "stdio") as streams:
        yield streams


@asynccontextmanager
async def traced_http(recorder: TraceRecorder, url: str, signer: Any = None) -> AsyncIterator[tuple[Any, Any]]:
    """A Streamable HTTP transport whose traffic and headers are recorded.

    ``signer`` is an optional httpx2 request hook that adds identity headers
    (the scenario's slice 4a). It runs first, so the trace shows the headers
    exactly as sent, with the signature redacted.
    """
    correlator = HttpCorrelator(recorder)
    request_hooks = [signer, correlator.on_request] if signer else [correlator.on_request]
    async with httpx2.AsyncClient(
        timeout=HTTP_TIMEOUT,
        event_hooks={"request": request_hooks, "response": [correlator.on_response]},
    ) as http_client:
        inner = streamable_http_client(url, http_client=http_client)
        # Outgoing messages are recorded by the request hook (with headers),
        # so the pump must not record them a second time.
        async with wiretap(inner, recorder, "http", record_outgoing=False, http_correlator=correlator) as streams:
            yield streams
```

### `workbench/scenario/__init__.py`

```python
"""Synthetic combatant-command scenario: directorate agents talking over MCP.

This package imagines the day DIA's chief AI officer described in August 2026:
a collection-management agent (J2) talking to operations and fires (J3),
contested logistics (J4), plans (J5) and C4/cyber (J6) agents.

Everything here is **synthetic**: a fictional theater (Blueland, Redland,
Grayland), fictional units, a fictional map grid and generated mission names
prefixed ``EX``. Every record and every tool result carries ``MARKING``. No
real places, units, adversaries, systems or frequencies appear anywhere.

Each directorate is its own MCP server (one process, one port) and also an MCP
client of the directorates it needs, so agent-to-agent traffic is ordinary MCP
``tools/call`` over Streamable HTTP. A correlation ID in ``_meta`` ties every
hop of one scenario run together in the trace.
"""

from __future__ import annotations

MARKING = "SYNTHETIC // UNCLASSIFIED // EXERCISE ONLY"

# Directorates in this slice, with their default local ports (8800 + number).
ROLES: dict[str, str] = {
    "J2": "Intelligence: collection management and all-source fusion",
    "J3": "Operations and fires",
    "J4": "Contested logistics",
    "J5": "Plans",
    "J6": "C4 and cyber",
}
DEFAULT_PORTS: dict[str, int] = {"J2": 8802, "J3": 8803, "J4": 8804, "J5": 8805, "J6": 8806}

# Custom _meta keys must not use the reserved io.modelcontextprotocol/ prefix;
# a reverse-DNS prefix of our own keeps them from clashing with anyone else's.
META_PREFIX = "io.github.mcp-workbench/"
CORRELATION_KEY = META_PREFIX + "correlationId"
CALLER_KEY = META_PREFIX + "callerAgent"

DEFAULT_SEED = 7
DEFAULT_GATEWAY_PORT = 8800  # slice 4a: the policy gateway in front of J2-J6
```

### `workbench/scenario/world.py`

```python
"""The synthetic world: a deterministic, seeded, all-source scenario.

``build_world(seed)`` always returns the same world for the same seed, so every
agent process can build its own copy and they agree without sharing files, and
nothing has to be carried into a secure network except this code.

What is in the world
--------------------
* A fictional theater: Blueland (host nation, with a coalition task force),
  Redland (opposing force) and Grayland (neutral). Locations are cells on a
  fictional 20 km grid, never real coordinates.
* Priority intelligence requirements (PIRs), hypotheses and named areas of
  interest (NAIs).
* Collection assets and the communications links they depend on (J6 owns the
  links, so J2 must ask J6 whether a feed is healthy).
* All-source reports (HUMINT, SIGINT, GEOINT, MASINT, OSINT), each rated with
  the public Admiralty (NATO) system: source reliability A-F and information
  credibility 1-6. Some reports are deliberately imperfect: stale imagery, a
  second-hand HUMINT report, OSINT echoes of one original story, a planted
  influence item and a contradicting report.
* Latent observations: what an asset *would* collect if tasked to an NAI.
  Retasking reveals them as new reports.
* Supply points and routes (J4), the plan and its decision points (J5),
  friendly forces (J3).
"""

from __future__ import annotations

import copy
import json
import random
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from workbench.scenario import DEFAULT_SEED, MARKING

# Scenario clock. Report ages are measured against this, not the wall clock,
# so results are reproducible. It is a fictional exercise date.
SCENARIO_NOW = datetime(2031, 5, 14, 6, 0, tzinfo=timezone.utc)

DISCIPLINES = ("HUMINT", "SIGINT", "GEOINT", "MASINT", "OSINT")

# Word lists for synthetic mission names. Always prefixed "EX" so a generated
# name can never be mistaken for a real operation.
_ADJECTIVES = ["AMBER", "GLASS", "QUIET", "IRON", "SILVER", "HOLLOW", "COBALT", "PATIENT", "WOVEN", "NORTHERN"]
_NOUNS = ["LATTICE", "HERON", "LANTERN", "MERIDIAN", "ANVIL", "TIDEWATER", "ORCHARD", "COMPASS", "KESTREL", "FOUNDRY"]


def mission_name(rng: random.Random) -> str:
    """A synthetic mission name such as ``EX AMBER LATTICE``."""
    return f"EX {rng.choice(_ADJECTIVES)} {rng.choice(_NOUNS)}"


def _ts(hours_ago: float) -> str:
    return (SCENARIO_NOW - timedelta(hours=hours_ago)).isoformat(timespec="minutes")


def _grid(rng: random.Random) -> str:
    return f"GRID {rng.randint(1, 19):02d}-{rng.randint(1, 19):02d}"


def build_world(seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Return a fresh, mutable copy of the world for ``seed``."""
    return copy.deepcopy(_cached_world(seed))


@lru_cache(maxsize=8)
def _cached_world(seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    names = []
    while len(names) < 3:
        name = mission_name(rng)
        if name not in names:
            names.append(name)
    operation, collection_plan, sustainment_op = names

    nais = {
        "NAI-01": {"description": "road junction east of the border crossing", "grid": _grid(rng)},
        "NAI-02": {"description": "river crossing site", "grid": _grid(rng)},
        "NAI-03": {"description": "rail yard", "grid": _grid(rng)},
        "NAI-04": {"description": "dispersed fuel and vehicle staging area", "grid": _grid(rng)},
        "NAI-05": {"description": "disused airstrip", "grid": _grid(rng)},
    }

    world: dict[str, Any] = {
        "marking": MARKING,
        "seed": seed,
        "scenario_time": SCENARIO_NOW.isoformat(timespec="minutes"),
        "theater": {
            "name": "Synthetic Theater AMBER",
            "countries": {
                "Blueland": "host nation; coalition task force deployed at its request",
                "Redland": "opposing force (OPFOR)",
                "Grayland": "neutral neighbour",
            },
            "grid_note": "Fictional 20 km grid. Not real coordinates.",
        },
        "missions": {
            "operation": operation,
            "collection_plan": collection_plan,
            "sustainment_operation": sustainment_op,
        },
        "nais": nais,
        "pirs": [
            {
                "id": "PIR-1",
                "question": "Is Redland establishing a forward logistics node to support an offensive toward Route BLUE-2?",
                "nais": ["NAI-04", "NAI-05"],
                "hypotheses": ["H-1"],
                "priority": 1,
            },
            {
                "id": "PIR-2",
                "question": "Will Redland reinforce the river crossing at NAI-02 within 72 hours?",
                "nais": ["NAI-02"],
                "hypotheses": ["H-2"],
                "priority": 2,
            },
        ],
        "hypotheses": {
            "H-1": {"statement": "Redland is establishing a forward logistics node at NAI-04.", "nai": "NAI-04", "pir": "PIR-1"},
            "H-2": {"statement": "Redland is reinforcing the river crossing at NAI-02.", "nai": "NAI-02", "pir": "PIR-2"},
        },
        # Collection assets. "link" is the J6 communications link the feed depends on.
        "assets": {
            "UAS-1": {"discipline": "GEOINT", "kind": "unmanned aircraft, full-motion video", "assigned_nai": "NAI-04", "link": "L-UAS-1"},
            "UAS-2": {"discipline": "GEOINT", "kind": "unmanned aircraft, full-motion video", "assigned_nai": "NAI-02", "link": "L-UAS-2"},
            "SAT-PASS": {"discipline": "GEOINT", "kind": "commercial-style imagery pass, every 24 h", "assigned_nai": None, "link": "L-SATCOM-1"},
            "SIG-TEAM-1": {"discipline": "SIGINT", "kind": "ground collection team", "assigned_nai": "NAI-04", "link": "L-SIG-1"},
            "GSN-ARRAY-1": {"discipline": "MASINT", "kind": "unattended ground sensor array", "assigned_nai": "NAI-04", "link": "L-GSN-1"},
            "HUMINT-TEAM-1": {"discipline": "HUMINT", "kind": "source operations team", "assigned_nai": None, "link": "L-SATCOM-1"},
            "OSINT-CELL": {"discipline": "OSINT", "kind": "open-source exploitation cell", "assigned_nai": None, "link": "L-SATCOM-1"},
        },
        # J6's view of the network. L-UAS-1 is degraded by cyber event CY-01.
        "links": {
            "L-UAS-1": {"kind": "UAS ground control and video downlink", "status": "DEGRADED", "cause": "CY-01", "latency_minutes": 45},
            "L-UAS-2": {"kind": "UAS ground control and video downlink", "status": "NOMINAL", "cause": None, "latency_minutes": 2},
            "L-SIG-1": {"kind": "SIGINT team reachback", "status": "NOMINAL", "cause": None, "latency_minutes": 5},
            "L-GSN-1": {"kind": "ground sensor relay", "status": "NOMINAL", "cause": None, "latency_minutes": 3},
            "L-SATCOM-1": {"kind": "theater SATCOM backbone", "status": "NOMINAL", "cause": None, "latency_minutes": 1},
        },
        "cyber_events": [
            {
                "id": "CY-01",
                "observed_at": _ts(3),
                "affects": ["L-UAS-1"],
                "summary": "Anomalous traffic and sustained packet loss on the UAS-1 control link. Possible interference; attribution not assessed.",
                "severity": "HIGH",
                "status": "OPEN",
            }
        ],
        "reports": [
            # --- H-1: forward logistics node at NAI-04 ------------------------
            {
                "id": "R-101", "discipline": "SIGINT", "asset": "SIG-TEAM-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "B", "credibility": "2", "observed_at": _ts(2), "reported_at": _ts(1.5),
                "summary": "Sharp rise in activity on a net assessed as Redland logistics coordination, centred on NAI-04.",
            },
            {
                "id": "R-102", "discipline": "GEOINT", "asset": "SAT-PASS", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "B", "credibility": "2", "observed_at": _ts(26), "reported_at": _ts(24),
                "summary": "Imagery shows roughly 30 tanker-type vehicles and new vehicle tracks at NAI-04. Cloud cover 10%.",
                "quality_notes": ["stale: collected 26 h ago"],
            },
            {
                "id": "R-103", "discipline": "HUMINT", "asset": "HUMINT-TEAM-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "C", "credibility": "3", "observed_at": _ts(10), "reported_at": _ts(8),
                "second_hand": True,
                "summary": "Source reports, through a relative who lives nearby, that fuel trucks have gathered near NAI-04.",
            },
            {
                "id": "R-104", "discipline": "MASINT", "asset": "GSN-ARRAY-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "B", "credibility": "2", "observed_at": _ts(1), "reported_at": _ts(0.5),
                "summary": "Ground sensors detect sustained heavy-vehicle traffic on the approaches to NAI-04. Sensor health nominal.",
            },
            {
                "id": "R-105", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "C", "credibility": "3", "observed_at": _ts(16), "reported_at": _ts(15),
                "origin_id": "ORIG-COURIER-0513",
                "summary": "Grayland regional news site reports fuel shortages at filling stations as Redland convoys pass near NAI-04.",
            },
            {
                "id": "R-106", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "D", "credibility": "3", "observed_at": _ts(14), "reported_at": _ts(13),
                "origin_id": "ORIG-COURIER-0513",
                "summary": "Social media post repeating the regional news story about fuel shortages near NAI-04.",
            },
            {
                "id": "R-107", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "supports", "reliability": "D", "credibility": "3", "observed_at": _ts(13), "reported_at": _ts(12),
                "origin_id": "ORIG-COURIER-0513",
                "summary": "Second social media account reposting the same fuel-shortage story, no new detail.",
            },
            {
                "id": "R-108", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "contradicts", "reliability": "E", "credibility": "5", "observed_at": _ts(6), "reported_at": _ts(6),
                "influence_indicators": [
                    "burst of near-identical posts from newly created accounts",
                    "no original imagery; recycled photo",
                    "narrative matches Redland state media within minutes",
                ],
                "summary": "Posts claim the NAI-04 area is a civilian fuel depot that coalition forces plan to strike.",
            },
            {
                "id": "R-109", "discipline": "HUMINT", "asset": "HUMINT-TEAM-1", "nai": "NAI-04", "hypothesis": "H-1",
                "stance": "contradicts", "reliability": "D", "credibility": "4", "observed_at": _ts(30), "reported_at": _ts(28),
                "summary": "A different source reports no unusual activity near NAI-04.",
            },
            # --- H-2: reinforcing the river crossing at NAI-02 ----------------
            {
                "id": "R-201", "discipline": "OSINT", "asset": "OSINT-CELL", "nai": "NAI-02", "hypothesis": "H-2",
                "stance": "supports", "reliability": "D", "credibility": "4", "observed_at": _ts(20), "reported_at": _ts(19),
                "origin_id": "ORIG-FORUM-0512",
                "summary": "Local forum post mentions engineer vehicles near the river.",
            },
            {
                "id": "R-202", "discipline": "GEOINT", "asset": "UAS-2", "nai": "NAI-02", "hypothesis": "H-2",
                "stance": "contradicts", "reliability": "B", "credibility": "2", "observed_at": _ts(4), "reported_at": _ts(3.5),
                "summary": "Full-motion video shows no engineer equipment and no new defensive works at the crossing.",
            },
            {
                "id": "R-203", "discipline": "HUMINT", "asset": "HUMINT-TEAM-1", "nai": "NAI-02", "hypothesis": "H-2",
                "stance": "supports", "reliability": "F", "credibility": "6", "observed_at": _ts(40), "reported_at": _ts(36),
                "summary": "Walk-in with no reporting history claims Redland will reinforce the crossing.",
            },
        ],
        # What an asset would report if tasked to an NAI (revealed by retasking).
        "latent_observations": {
            "GEOINT:NAI-04": {
                "hypothesis": "H-1", "stance": "supports", "reliability": "B", "credibility": "2",
                "summary": "Full-motion video shows 40+ tanker-type vehicles, bulk fuel bladders and a guarded perimeter at NAI-04.",
            },
            "GEOINT:NAI-05": {
                "hypothesis": "H-1", "stance": "neutral", "reliability": "B", "credibility": "2",
                "summary": "Full-motion video shows the airstrip unused; no aircraft or fuel stocks.",
            },
            "GEOINT:NAI-02": {
                "hypothesis": "H-2", "stance": "contradicts", "reliability": "B", "credibility": "2",
                "summary": "Full-motion video again shows no engineer activity at the crossing.",
            },
        },
        "logistics": {
            "supply_points": {
                "SP-ALPHA": {"grid": _grid(rng), "fuel_days_of_supply": 4.5, "ammunition_days_of_supply": 6.0},
                "SP-BRAVO": {"grid": _grid(rng), "fuel_days_of_supply": 2.0, "ammunition_days_of_supply": 3.5},
            },
            "routes": {
                "BLUE-1": {"from": "SP-ALPHA", "to": "SP-BRAVO", "transit_hours": 9, "near_nais": ["NAI-01"]},
                "BLUE-2": {"from": "SP-ALPHA", "to": "SP-BRAVO", "transit_hours": 3, "near_nais": ["NAI-04"]},
            },
            "daily_fuel_consumption_days": 1.0,
        },
        "plan": {
            "operation": operation,
            "current_phase": "Phase II (shape)",
            "phases": ["Phase I (deter)", "Phase II (shape)", "Phase III (defend)", "Phase IV (stabilize)"],
            "decision_points": [
                {
                    "id": "DP-2",
                    "condition": {"hypothesis": "H-1", "min_likelihood": 0.55, "min_confidence": "moderate"},
                    "if_met": "Commander decides whether to execute Branch Plan B2: shift sustainment to Route BLUE-1 and nominate the NAI-04 node for engagement.",
                    "if_not_met": "Continue Phase II; keep collection focus on NAI-04.",
                },
                {
                    "id": "DP-3",
                    "condition": {"hypothesis": "H-2", "min_likelihood": 0.55, "min_confidence": "moderate"},
                    "if_met": "Commander decides whether to reposition engineer and air defense assets to cover NAI-02.",
                    "if_not_met": "No change at NAI-02.",
                },
            ],
        },
        "friendly_forces": [
            {"unit": "Coalition Task Force SYNTH (notional)", "role": "joint headquarters"},
            {"unit": "1st Blueland Mechanized Brigade (notional)", "role": "main effort, east sector"},
            {"unit": "Coalition Fires Battalion (notional)", "role": "general support"},
        ],
    }
    for report in world["reports"]:
        report["marking"] = MARKING
        report.setdefault("second_hand", False)
        report.setdefault("origin_id", report["id"])
        report.setdefault("influence_indicators", [])
        report.setdefault("quality_notes", [])
    return world


def main() -> None:
    """``python -m workbench.scenario.world [seed]``: print the world as JSON."""
    import sys

    seed = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SEED
    print(json.dumps(build_world(seed), indent=2))


if __name__ == "__main__":
    main()
```

### `workbench/scenario/fusion.py`

```python
"""All-source fusion: from rated reports to likelihood and analytic confidence.

The method is deliberately simple and fully visible, because the point is to
teach, not to be a real analytic engine. Every number below is a notional
teaching constant, not doctrine.

1. **Weight each report** by:
   * source reliability (Admiralty A-F) and information credibility (1-6),
   * freshness (age against the scenario clock),
   * a penalty when the report is second-hand,
   * the health of the feed it came through (J6 link status).
2. **Count echoes once.** Reports that share an ``origin_id`` (one news story
   and its reposts) are one piece of evidence: only the strongest counts.
3. **Set aside suspected influence items** (reports with influence indicators).
   They are listed, never counted for or against.
4. **Net evidence** = supporting weight - contradicting weight, turned into a
   probability with a sceptical logistic curve (one decent report alone does
   not move a claim past even chance).
5. **Likelihood words** follow the public ICD 203 estimative scale.
6. **Confidence** (low / moderate / high) is about the side the evidence
   favours: how many *independent disciplines* agree, whether a strong fresh
   report exists, and whether significant evidence the other way stands.
   High needs 3+ disciplines and a strong fresh report; moderate needs 2
   disciplines or one strong fresh report; significant opposing evidence
   lowers it one step.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

RELIABILITY_WEIGHT = {"A": 1.0, "B": 0.8, "C": 0.6, "D": 0.4, "E": 0.2, "F": 0.3}
RELIABILITY_MEANING = {
    "A": "completely reliable", "B": "usually reliable", "C": "fairly reliable",
    "D": "not usually reliable", "E": "unreliable", "F": "reliability cannot be judged",
}
CREDIBILITY_WEIGHT = {"1": 1.0, "2": 0.8, "3": 0.6, "4": 0.4, "5": 0.2, "6": 0.3}
CREDIBILITY_MEANING = {
    "1": "confirmed by other sources", "2": "probably true", "3": "possibly true",
    "4": "doubtful", "5": "improbable", "6": "truth cannot be judged",
}
FEED_WEIGHT = {"NOMINAL": 1.0, "DEGRADED": 0.6, "OFFLINE": 0.0, "UNKNOWN": 0.5}
SECOND_HAND_FACTOR = 0.7

FRESH_HOURS = 6       # at or under: full weight
RECENT_HOURS = 24     # at or under: half weight; older: quarter weight

CORROBORATION_FLOOR = 0.3      # a discipline "corroborates" if one of its reports weighs this much
SIGNIFICANT_CONTRADICTION = 0.3
SCEPTICISM_OFFSET = 1.0        # net evidence needed to reach even chance
SLOPE = 1.5

# ICD 203 estimative language: (upper bound of probability, words).
LIKELIHOOD_SCALE = [
    (0.05, "almost no chance"),
    (0.20, "very unlikely"),
    (0.45, "unlikely"),
    (0.55, "roughly even chance"),
    (0.80, "likely"),
    (0.95, "very likely"),
    (1.01, "almost certain"),
]
CONFIDENCE_ORDER = ["low", "moderate", "high"]


def freshness(age_hours: float) -> float:
    if age_hours <= FRESH_HOURS:
        return 1.0
    if age_hours <= RECENT_HOURS:
        return 0.5
    return 0.25


def likelihood_words(probability: float) -> str:
    for upper, words in LIKELIHOOD_SCALE:
        if probability < upper:
            return words
    return LIKELIHOOD_SCALE[-1][1]


def age_hours(observed_at: str, now: datetime) -> float:
    return round((now - datetime.fromisoformat(observed_at)).total_seconds() / 3600, 1)


def weigh_report(report: Mapping[str, Any], feed_status: str, now: datetime) -> dict[str, Any]:
    """Return the report's weight and the factors that produced it."""
    age = age_hours(report["observed_at"], now)
    factors = {
        "reliability": RELIABILITY_WEIGHT[report["reliability"]],
        "credibility": CREDIBILITY_WEIGHT[report["credibility"]],
        "freshness": freshness(age),
        "second_hand": SECOND_HAND_FACTOR if report.get("second_hand") else 1.0,
        "feed": FEED_WEIGHT.get(feed_status, FEED_WEIGHT["UNKNOWN"]),
    }
    weight = math.prod(factors.values())
    return {
        "report_id": report["id"],
        "discipline": report["discipline"],
        "stance": report["stance"],
        "rating": f"{report['reliability']}{report['credibility']}",
        "rating_meaning": f"{RELIABILITY_MEANING[report['reliability']]}; {CREDIBILITY_MEANING[report['credibility']]}",
        "age_hours": age,
        "feed_status": feed_status,
        "factors": factors,
        "weight": round(weight, 3),
        "origin_id": report.get("origin_id", report["id"]),
    }


def fuse(
    reports: Iterable[Mapping[str, Any]],
    feed_status_by_asset: Mapping[str, str],
    now: datetime,
) -> dict[str, Any]:
    """Fuse the reports bearing on one hypothesis into an assessment."""
    weighed: list[dict[str, Any]] = []
    set_aside: list[dict[str, Any]] = []
    for report in reports:
        if report.get("influence_indicators"):
            set_aside.append({
                "report_id": report["id"],
                "discipline": report["discipline"],
                "reason": "suspected influence operation: " + "; ".join(report["influence_indicators"]),
            })
            continue
        if report["stance"] not in ("supports", "contradicts"):
            continue
        status = feed_status_by_asset.get(report.get("asset", ""), "UNKNOWN")
        weighed.append(weigh_report(report, status, now))

    # Echoes: keep only the strongest report per origin.
    counted: dict[str, dict[str, Any]] = {}
    echoes: list[dict[str, Any]] = []
    for item in sorted(weighed, key=lambda w: w["weight"], reverse=True):
        key = item["origin_id"]
        if key in counted:
            item["counted"] = False
            item["note"] = f"echo of {counted[key]['report_id']}; counted once"
            echoes.append(item)
        else:
            item["counted"] = True
            counted[key] = item
    evidence = list(counted.values())

    support = sum(e["weight"] for e in evidence if e["stance"] == "supports")
    contra = sum(e["weight"] for e in evidence if e["stance"] == "contradicts")
    net = support - contra
    probability = 1 / (1 + math.exp(-SLOPE * (net - SCEPTICISM_OFFSET)))

    # Confidence is about the side the evidence favours: for a claim the evidence
    # refutes, strong contradicting reporting is what makes us confident.
    side = "supports" if net >= 0 else "contradicts"
    opposing = contra if side == "supports" else support
    corroborating = sorted({e["discipline"] for e in evidence if e["stance"] == side and e["weight"] >= CORROBORATION_FLOOR})
    strong_fresh = [
        e["report_id"] for e in evidence
        if e["stance"] == side and e["factors"]["freshness"] == 1.0
        and e["factors"]["reliability"] >= 0.8 and e["factors"]["credibility"] >= 0.8 and e["factors"]["feed"] == 1.0
    ]
    contradiction_significant = opposing >= SIGNIFICANT_CONTRADICTION

    if len(corroborating) >= 3 and strong_fresh:
        confidence = "high"
    elif len(corroborating) >= 2 or strong_fresh:
        confidence = "moderate"
    else:
        confidence = "low"
    if contradiction_significant and confidence != "low":
        confidence = CONFIDENCE_ORDER[CONFIDENCE_ORDER.index(confidence) - 1]

    drivers: list[str] = []
    drivers.append(
        f"evidence {'supports' if side == 'supports' else 'refutes'} the hypothesis; "
        f"{len(corroborating)} independent discipline(s) agree"
        + (f": {', '.join(corroborating)}" if corroborating else "")
    )
    if strong_fresh:
        drivers.append(f"strong fresh reporting (B2 or better, under {FRESH_HOURS} h, healthy feed): {', '.join(strong_fresh)}")
    else:
        drivers.append(f"no strong fresh report (B2 or better, under {FRESH_HOURS} h, healthy feed)")
    for e in evidence:
        if e["factors"]["freshness"] < 1.0 and e["stance"] == side and e["factors"]["reliability"] >= 0.8:
            drivers.append(f"{e['report_id']} ({e['discipline']}) is {e['age_hours']} h old, so it counts for less")
        if e["factors"]["second_hand"] < 1.0:
            drivers.append(f"{e['report_id']} ({e['discipline']}) is second-hand")
        if e["factors"]["feed"] < 1.0:
            drivers.append(f"{e['report_id']} came through a {e['feed_status']} feed")
    if echoes:
        drivers.append(f"{len(echoes)} echo report(s) counted once with their original")
    if set_aside:
        drivers.append(f"{len(set_aside)} report(s) set aside as suspected influence items")
    if opposing:
        drivers.append(
            f"opposing weight {opposing:.2f}" + (" is significant and lowers confidence" if contradiction_significant else " is outweighed")
        )

    would_change: list[str] = []
    if confidence != "high":
        missing = [d for d in ("GEOINT", "SIGINT", "MASINT", "HUMINT") if d not in corroborating]
        if missing:
            would_change.append(f"fresh corroboration from {', '.join(missing)}")
        if not strong_fresh:
            would_change.append(f"a B2-or-better report under {FRESH_HOURS} h old through a healthy feed")
    would_change.append("credible reporting the other way from an independent discipline would lower confidence")

    return {
        "probability": round(probability, 2),
        "likelihood": likelihood_words(probability),
        "confidence": confidence,
        "net_evidence": round(net, 3),
        "supporting_weight": round(support, 3),
        "contradicting_weight": round(contra, 3),
        "evidence_favours": side,
        "corroborating_disciplines": corroborating,
        "drivers": drivers,
        "would_change": would_change,
        "evidence": evidence,
        "echoes": echoes,
        "set_aside": set_aside,
    }


def confidence_at_least(actual: str, minimum: str) -> bool:
    return CONFIDENCE_ORDER.index(actual) >= CONFIDENCE_ORDER.index(minimum)
```

### `workbench/scenario/agents.py`

```python
"""The directorate agents: J2, J3, J4, J5 and J6 as MCP servers.

Agent-to-agent over MCP
-----------------------
Each directorate runs as its own MCP server (its own process and port). When
an agent needs another directorate, it becomes an MCP *client* of that agent
and calls its tools with ordinary ``tools/call`` over Streamable HTTP. So
"agents talking to agents" needs no new protocol here: an agent is a server
to its callers and a client to its peers.

Why HTTP: several agents call J2 (J3, J4 and J5 all ask it for assessments).
Over stdio each caller would launch its own private J2 with its own memory, so
J2's retasking would be invisible to the others. Over HTTP they all reach the
same J2 process (see ``server_status`` in the glossary server).

Correlation: the caller puts a correlation ID and its own name in ``_meta``
(keys under ``io.github.mcp-workbench/``). Each agent copies the ID onto every
call it makes, so the trace files of all five agents can be joined into one
chain of hops.

Each agent's own reasoning is plain Python, so every answer is reproducible.
In slice 3 a model can choose which of these tools the host calls
(``driver.py``); the tools themselves, and what they return, do not change.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import TextContent, ToolAnnotations

from workbench import __version__
from workbench.client import connect
from workbench.scenario import CALLER_KEY, CORRELATION_KEY, MARKING, META_PREFIX, ROLES
from workbench.scenario.approval import verify_approval
from workbench.scenario.fusion import FRESH_HOURS, age_hours, confidence_at_least, fuse
from workbench.scenario.world import SCENARIO_NOW
from workbench.trace import TraceRecorder

APPROVAL_KEY = META_PREFIX + "humanApproval"

READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)
CHANGES_STATE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
IRREVERSIBLE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)

# Assets that can be moved to a new NAI (imagery passes, HUMINT and OSINT cannot).
TASKABLE_ASSETS = {"UAS-1", "UAS-2", "SIG-TEAM-1", "GSN-ARRAY-1"}

NaiId = Annotated[str, Field(pattern=r"^NAI-\d{2}$", description="Named area of interest, e.g. 'NAI-04'.", examples=["NAI-04"])]
HypothesisId = Annotated[str, Field(pattern=r"^H-\d+$", description="Hypothesis ID, e.g. 'H-1'.", examples=["H-1"])]


class StaffProduct(BaseModel):
    """Every tool result: a marked staff product (this becomes the outputSchema)."""

    marking: str = Field(description="Classification-style marking. Always synthetic.")
    agent: str = Field(description="Directorate that produced this product.")
    product: str = Field(description="What this product is.")
    correlation_id: str | None = Field(description="Scenario run this product belongs to, from _meta.")
    data: dict[str, Any] = Field(description="The product's content.")


def correlation_of(ctx: Context) -> str | None:
    meta = ctx.request_context.meta or {}
    value = meta.get(CORRELATION_KEY)
    return str(value) if value is not None else None


class Peers:
    """This agent's MCP connections to the other directorates."""

    def __init__(self, role: str, urls: dict[str, str], recorder: TraceRecorder, signer: Any = None) -> None:
        self.role = role
        self.urls = urls
        self.recorder = recorder
        self.signer = signer  # slice 4a: signs each call as this agent (None without the gateway)

    async def call(self, ctx: Context, peer: str, tool: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call ``peer``'s ``tool`` and return its product's ``data``."""
        url = self.urls.get(peer)
        if url is None:
            raise ToolError(f"{self.role} has no connection configured for {peer}.")
        meta = {CORRELATION_KEY: correlation_of(ctx) or "uncorrelated", CALLER_KEY: self.role}
        try:
            async with connect("http", self.recorder, url=url, signer=self.signer) as client:
                result = await client.call_tool(tool, arguments or {}, meta=meta)
        except ToolError:
            raise
        except Exception as exc:  # network failure, peer down
            raise ToolError(f"{self.role} could not reach {peer} at {url}: {exc}") from exc
        if result.is_error or not result.structured_content:
            text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
            raise ToolError(f"{peer}.{tool} failed: {text}")
        return dict(result.structured_content["data"])


def _server(role: str) -> MCPServer:
    return MCPServer(
        f"scenario-{role.lower()}",
        title=f"{role} agent ({ROLES[role]})",
        version=__version__,
        instructions=(
            f"You are connected to the {role} agent ({ROLES[role]}) in a synthetic exercise. "
            f"All content is marked {MARKING}. Products are notional and for training only."
        ),
        log_level="WARNING",
    )


def _product(role: str, product: str, ctx: Context, data: dict[str, Any]) -> StaffProduct:
    return StaffProduct(marking=MARKING, agent=role, product=product, correlation_id=correlation_of(ctx), data=data)


# --------------------------------------------------------------------------- J6
def build_j6(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J6")

    @mcp.tool(title="List communications links", annotations=READ_ONLY,
              description="List every communications link J6 manages, with status (NOMINAL, DEGRADED, OFFLINE), cause and latency. Collection feeds depend on these links.")
    async def list_links(ctx: Context) -> StaffProduct:
        return _product("J6", "link status board", ctx, {"links": world["links"]})

    @mcp.tool(title="Get one link's status", annotations=READ_ONLY,
              description="Status of one communications link, e.g. 'L-UAS-1', including any open cyber event affecting it.")
    async def get_link_status(link_id: Annotated[str, Field(pattern=r"^L-[A-Z0-9-]+$", examples=["L-UAS-1"])], ctx: Context) -> StaffProduct:
        link = world["links"].get(link_id)
        if link is None:
            raise ToolError(f"Unknown link '{link_id}'. Known links: {', '.join(world['links'])}.")
        events = [e for e in world["cyber_events"] if link_id in e["affects"]]
        return _product("J6", "link status", ctx, {"link_id": link_id, **link, "cyber_events": events})

    @mcp.tool(title="List cyber events", annotations=READ_ONLY,
              description="Open and closed cyber events J6 is tracking, with the links they affect.")
    async def list_cyber_events(ctx: Context) -> StaffProduct:
        return _product("J6", "cyber event log", ctx, {"events": world["cyber_events"]})

    return mcp


# --------------------------------------------------------------------------- J2
def build_j2(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J2")
    next_report = {"n": 901}

    async def feed_status(ctx: Context) -> tuple[dict[str, str], dict[str, Any]]:
        links = (await peers.call(ctx, "J6", "list_links"))["links"]
        status = {asset: links.get(a["link"], {}).get("status", "UNKNOWN") for asset, a in world["assets"].items()}
        return status, links

    @mcp.tool(title="List intelligence requirements", annotations=READ_ONLY,
              description="List the priority intelligence requirements (PIRs), their hypotheses and the named areas of interest (NAIs) they cover.")
    async def list_requirements(ctx: Context) -> StaffProduct:
        return _product("J2", "requirements", ctx, {
            "missions": world["missions"], "pirs": world["pirs"], "hypotheses": world["hypotheses"], "nais": world["nais"],
        })

    @mcp.tool(title="Query all-source reports", annotations=READ_ONLY,
              description="Return raw all-source reports (HUMINT, SIGINT, GEOINT, MASINT, OSINT) with their Admiralty ratings, filtered by NAI, discipline or hypothesis. Use all_source_assessment for a fused judgement.")
    async def query_reports(
        ctx: Context,
        nai_id: Annotated[str | None, Field(description="Filter by NAI, e.g. 'NAI-04'.")] = None,
        discipline: Annotated[Literal["HUMINT", "SIGINT", "GEOINT", "MASINT", "OSINT"] | None, Field(description="Filter by discipline.")] = None,
        hypothesis_id: Annotated[str | None, Field(description="Filter by hypothesis, e.g. 'H-1'.")] = None,
    ) -> StaffProduct:
        reports = [
            r for r in world["reports"]
            if (nai_id is None or r["nai"] == nai_id)
            and (discipline is None or r["discipline"] == discipline)
            and (hypothesis_id is None or r["hypothesis"] == hypothesis_id)
        ]
        return _product("J2", "report extract", ctx, {"count": len(reports), "reports": reports})

    @mcp.tool(title="Report feed quality", annotations=READ_ONLY,
              description="Data-quality profile of every collection feed: link status from J6, latency, and discipline-specific quality notes (imagery age, source ratings, OSINT echoes and influence indicators, sensor health).")
    async def get_feed_quality(ctx: Context) -> StaffProduct:
        status, links = await feed_status(ctx)
        feeds = []
        for asset_id, asset in world["assets"].items():
            mine = [r for r in world["reports"] if r["asset"] == asset_id]
            notes: list[str] = []
            if asset["discipline"] == "GEOINT" and mine:
                newest = min(age_hours(r["observed_at"], SCENARIO_NOW) for r in mine)
                notes.append(f"newest imagery {newest} h old")
            if asset["discipline"] == "HUMINT":
                ratings = sorted({r["reliability"] + r["credibility"] for r in mine})
                second = sum(1 for r in mine if r["second_hand"])
                notes.append(f"source ratings {', '.join(ratings)}; {second} second-hand report(s)")
            if asset["discipline"] == "OSINT":
                origins = {r["origin_id"] for r in mine}
                flagged = sum(1 for r in mine if r["influence_indicators"])
                notes.append(f"{len(mine)} items from {len(origins)} original stories; {flagged} flagged as possible influence")
            link = links.get(asset["link"], {})
            if link.get("status") != "NOMINAL":
                notes.append(f"link {asset['link']} {link.get('status')} ({link.get('cause')}); expect gaps and delay")
            feeds.append({
                "asset": asset_id, "discipline": asset["discipline"], "kind": asset["kind"],
                "assigned_nai": asset["assigned_nai"], "link": asset["link"], "status": status[asset_id],
                "latency_minutes": link.get("latency_minutes"), "reports_held": len(mine), "quality_notes": notes,
            })
        return _product("J2", "feed quality", ctx, {"feeds": feeds})

    @mcp.tool(title="Assess collection gaps", annotations=READ_ONLY,
              description="For one PIR, show which disciplines have fresh coverage of each NAI, where the gaps are, and which healthy assets could fill them. Checks link health with J6.")
    async def assess_collection_gaps(pir_id: Annotated[str, Field(pattern=r"^PIR-\d+$", examples=["PIR-1"])], ctx: Context) -> StaffProduct:
        pir = next((p for p in world["pirs"] if p["id"] == pir_id), None)
        if pir is None:
            raise ToolError(f"Unknown PIR '{pir_id}'. Known: {', '.join(p['id'] for p in world['pirs'])}.")
        status, links = await feed_status(ctx)
        by_nai = []
        recommendations = []
        for nai in pir["nais"]:
            coverage = {}
            for disc in ("GEOINT", "SIGINT", "MASINT", "HUMINT", "OSINT"):
                ages = [age_hours(r["observed_at"], SCENARIO_NOW) for r in world["reports"] if r["nai"] == nai and r["discipline"] == disc]
                coverage[disc] = min(ages) if ages else None
            gaps = [d for d in ("GEOINT", "SIGINT", "MASINT") if coverage[d] is None or coverage[d] > FRESH_HOURS]
            blocked = [
                {"asset": a, "link": world["assets"][a]["link"], "status": status[a], "cause": links[world["assets"][a]["link"]].get("cause")}
                for a in world["assets"] if world["assets"][a]["assigned_nai"] == nai and status[a] != "NOMINAL"
            ]
            for disc in gaps:
                candidates = [
                    a for a in TASKABLE_ASSETS
                    if world["assets"][a]["discipline"] == disc and status[a] == "NOMINAL" and world["assets"][a]["assigned_nai"] != nai
                ]
                for a in sorted(candidates):
                    recommendations.append({
                        "asset": a, "to_nai": nai, "discipline": disc,
                        "currently_on": world["assets"][a]["assigned_nai"],
                        "why": f"{disc} coverage of {nai} is " + ("missing" if coverage[disc] is None else f"{coverage[disc]} h old")
                        + (f"; assigned asset(s) {', '.join(b['asset'] for b in blocked)} degraded" if blocked else ""),
                    })
            by_nai.append({"nai": nai, "freshest_report_age_hours": coverage, "gaps": gaps, "degraded_assets": blocked})
        return _product("J2", "collection gap analysis", ctx, {"pir": pir, "by_nai": by_nai, "recommendations": recommendations})

    @mcp.tool(title="Retask a collection asset", annotations=CHANGES_STATE,
              description="Move a collection asset to a new NAI and return what it collects there. Changes the collection plan, so the host may notify a human operator (human on the loop). Fails if the asset's link is not NOMINAL according to J6.")
    async def retask_asset(
        asset_id: Annotated[str, Field(description="Asset to move, e.g. 'UAS-2'.", examples=["UAS-2"])],
        nai_id: NaiId,
        reason: Annotated[str, Field(min_length=3, max_length=300, description="Why the asset is being moved.")],
        ctx: Context,
    ) -> StaffProduct:
        if asset_id not in TASKABLE_ASSETS:
            raise ToolError(f"'{asset_id}' cannot be retasked. Taskable assets: {', '.join(sorted(TASKABLE_ASSETS))}.")
        if nai_id not in world["nais"]:
            raise ToolError(f"Unknown NAI '{nai_id}'.")
        asset = world["assets"][asset_id]
        link = await peers.call(ctx, "J6", "get_link_status", {"link_id": asset["link"]})
        if link["status"] != "NOMINAL":
            raise ToolError(f"{asset_id} cannot be retasked: J6 reports link {asset['link']} {link['status']} ({link.get('cause')}).")
        previous = asset["assigned_nai"]
        asset["assigned_nai"] = nai_id
        latent = world["latent_observations"].get(f"{asset['discipline']}:{nai_id}")
        report_id = f"R-{next_report['n']}"
        next_report["n"] += 1
        observed = SCENARIO_NOW.isoformat(timespec="minutes")
        report = {
            "id": report_id, "discipline": asset["discipline"], "asset": asset_id, "nai": nai_id,
            "hypothesis": latent["hypothesis"] if latent else None,
            "stance": latent["stance"] if latent else "neutral",
            "reliability": latent["reliability"] if latent else "B", "credibility": latent["credibility"] if latent else "2",
            "observed_at": observed, "reported_at": observed, "second_hand": False, "origin_id": report_id,
            "influence_indicators": [], "quality_notes": [], "marking": MARKING,
            "summary": latent["summary"] if latent else f"No significant activity observed at {nai_id}.",
        }
        world["reports"].append(report)
        return _product("J2", "retasking order and first report", ctx, {
            "asset": asset_id, "from_nai": previous, "to_nai": nai_id, "reason": reason, "new_report": report,
        })

    @mcp.tool(title="All-source assessment", annotations=READ_ONLY,
              description="Fuse every report bearing on a hypothesis into a likelihood (ICD 203 words) and an analytic confidence (low, moderate, high), with the drivers of that confidence, what would change it, per-report weights, echoes counted once and suspected influence items set aside. Checks feed health with J6.")
    async def all_source_assessment(hypothesis_id: HypothesisId, ctx: Context) -> StaffProduct:
        hyp = world["hypotheses"].get(hypothesis_id)
        if hyp is None:
            raise ToolError(f"Unknown hypothesis '{hypothesis_id}'. Known: {', '.join(world['hypotheses'])}.")
        status, _ = await feed_status(ctx)
        reports = [r for r in world["reports"] if r["hypothesis"] == hypothesis_id]
        assessment = fuse(reports, status, SCENARIO_NOW)
        return _product("J2", "all-source assessment", ctx, {
            "hypothesis_id": hypothesis_id, **hyp, "as_of": world["scenario_time"], "assessment": assessment,
        })

    return mcp


# --------------------------------------------------------------------------- J4
def build_j4(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J4")
    log = world["logistics"]

    @mcp.tool(title="List supply points", annotations=READ_ONLY,
              description="Supply points with fuel and ammunition days of supply.")
    async def list_supply_points(ctx: Context) -> StaffProduct:
        return _product("J4", "supply status", ctx, {"supply_points": log["supply_points"], "routes": log["routes"]})

    @mcp.tool(title="Check route sustainment", annotations=READ_ONLY,
              description="Assess whether a main supply route can sustain the force under threat: asks J2 for threat assessments near the route, then reports convoy risk, days of supply and an alternative if the route is contested.")
    async def check_route_sustainment(route_id: Annotated[str, Field(pattern=r"^BLUE-\d$", examples=["BLUE-2"])], ctx: Context) -> StaffProduct:
        route = log["routes"].get(route_id)
        if route is None:
            raise ToolError(f"Unknown route '{route_id}'. Known: {', '.join(log['routes'])}.")
        threats = []
        for hyp_id, hyp in world["hypotheses"].items():
            if hyp["nai"] in route["near_nais"]:
                a = (await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hyp_id}))["assessment"]
                threats.append({"hypothesis": hyp_id, "likelihood": a["likelihood"], "probability": a["probability"], "confidence": a["confidence"]})
        contested = any(t["probability"] >= 0.55 and confidence_at_least(t["confidence"], "moderate") for t in threats)
        risk = "HIGH" if contested else ("ELEVATED" if any(t["probability"] >= 0.45 for t in threats) else "LOW")
        dest = log["supply_points"][route["to"]]
        data: dict[str, Any] = {
            "route": route_id, **route, "convoy_risk": risk, "threats": threats,
            "destination_fuel_days_of_supply": dest["fuel_days_of_supply"],
        }
        if risk != "LOW":
            alts = [(rid, r) for rid, r in log["routes"].items() if rid != route_id and r["to"] == route["to"]]
            if alts:
                alt_id, alt = alts[0]
                extra = alt["transit_hours"] - route["transit_hours"]
                after = round(dest["fuel_days_of_supply"] - log["daily_fuel_consumption_days"] * extra / 24, 2)
                data["recommendation"] = (
                    f"Shift convoys to {alt_id}: +{extra} h transit; {route['to']} fuel falls to {after} days of supply before the first convoy arrives."
                )
        return _product("J4", "route sustainment estimate", ctx, data)

    return mcp


# --------------------------------------------------------------------------- J5
def build_j5(world: dict[str, Any], peers: Peers) -> MCPServer:
    mcp = _server("J5")
    plan = world["plan"]

    @mcp.tool(title="Get the plan", annotations=READ_ONLY,
              description="The operation plan: phases, current phase and decision points with their conditions.")
    async def get_plan(ctx: Context) -> StaffProduct:
        return _product("J5", "plan summary", ctx, plan)

    @mcp.tool(title="Assess plan impact", annotations=READ_ONLY,
              description="Ask J2 for the current assessment of a hypothesis and report which decision points it triggers and what the plan says to do. The decision itself belongs to the commander.")
    async def assess_plan_impact(hypothesis_id: HypothesisId, ctx: Context) -> StaffProduct:
        a = (await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hypothesis_id}))["assessment"]
        points = []
        for dp in plan["decision_points"]:
            cond = dp["condition"]
            if cond["hypothesis"] != hypothesis_id:
                continue
            met = a["probability"] >= cond["min_likelihood"] and confidence_at_least(a["confidence"], cond["min_confidence"])
            points.append({"id": dp["id"], "condition_met": met, "consequence": dp["if_met"] if met else dp["if_not_met"]})
        return _product("J5", "plan impact assessment", ctx, {
            "operation": plan["operation"], "current_phase": plan["current_phase"], "hypothesis_id": hypothesis_id,
            "likelihood": a["likelihood"], "confidence": a["confidence"], "decision_points": points,
            "note": "Decision points inform the commander; they do not decide.",
        })

    return mcp


# --------------------------------------------------------------------------- J3
def build_j3(world: dict[str, Any], peers: Peers, approval_public_key: str | None = None) -> MCPServer:
    """J3. ``approval_public_key`` (slice 4b) verifies the host's signed human approvals."""
    mcp = _server("J3")
    nominations: dict[str, dict[str, Any]] = {}

    def hypothesis_for(nai_id: str) -> str:
        for hyp_id, hyp in world["hypotheses"].items():
            if hyp["nai"] == nai_id:
                return hyp_id
        raise ToolError(f"No hypothesis covers {nai_id}.")

    @mcp.tool(title="Get the operational picture", annotations=READ_ONLY,
              description="Current operation, phase, friendly forces (notional) and named areas of interest.")
    async def get_operational_picture(ctx: Context) -> StaffProduct:
        return _product("J3", "operational picture", ctx, {
            "operation": world["missions"]["operation"], "phase": world["plan"]["current_phase"],
            "friendly_forces": world["friendly_forces"], "nais": world["nais"],
        })

    @mcp.tool(title="Request staff estimates", annotations=READ_ONLY,
              description="For one NAI, gather the staff: J2's all-source assessment, J4's sustainment estimate for routes near it, and J5's plan impact. Returns one combined estimate.")
    async def request_staff_estimates(nai_id: NaiId, ctx: Context) -> StaffProduct:
        hyp_id = hypothesis_for(nai_id)
        j2 = await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hyp_id})
        routes = [rid for rid, r in world["logistics"]["routes"].items() if nai_id in r["near_nais"]]
        j4 = [await peers.call(ctx, "J4", "check_route_sustainment", {"route_id": rid}) for rid in routes]
        j5 = await peers.call(ctx, "J5", "assess_plan_impact", {"hypothesis_id": hyp_id})
        a = j2["assessment"]
        return _product("J3", "combined staff estimate", ctx, {
            "nai": nai_id, "hypothesis": j2["statement"],
            "J2": {"likelihood": a["likelihood"], "probability": a["probability"], "confidence": a["confidence"], "drivers": a["drivers"]},
            "J4": [{"route": e["route"], "convoy_risk": e["convoy_risk"], "recommendation": e.get("recommendation")} for e in j4],
            "J5": {"decision_points": j5["decision_points"]},
        })

    @mcp.tool(title="Nominate for engagement", annotations=CHANGES_STATE,
              description="Nominate the activity at an NAI for engagement, attaching J2's current evidence and confidence. Only creates a nomination: nothing happens until a human decides with decide_engagement. Refused unless J2 assesses the hypothesis at least 'likely' with at least moderate confidence.")
    async def nominate_for_engagement(
        nai_id: NaiId,
        rationale: Annotated[str, Field(min_length=3, max_length=500, description="Why this nomination is proposed.")],
        ctx: Context,
    ) -> StaffProduct:
        hyp_id = hypothesis_for(nai_id)
        j2 = await peers.call(ctx, "J2", "all_source_assessment", {"hypothesis_id": hyp_id})
        a = j2["assessment"]
        if not (a["probability"] >= 0.55 and confidence_at_least(a["confidence"], "moderate")):
            raise ToolError(f"Nomination refused: J2 assesses {hyp_id} as {a['likelihood']} with {a['confidence']} confidence; criteria are at least 'likely' and moderate.")
        nom_id = f"N-{len(nominations) + 1}"
        nominations[nom_id] = {
            "id": nom_id, "nai": nai_id, "hypothesis": hyp_id, "rationale": rationale,
            "status": "PENDING_HUMAN_DECISION",
            "evidence": {
                "likelihood": a["likelihood"], "probability": a["probability"], "confidence": a["confidence"],
                "drivers": a["drivers"], "would_change": a["would_change"],
                "reports": [{"id": e["report_id"], "discipline": e["discipline"], "rating": e["rating"], "age_hours": e["age_hours"], "weight": e["weight"]} for e in a["evidence"]],
                "set_aside": a["set_aside"],
            },
            "nominated_at": (SCENARIO_NOW + timedelta(minutes=5)).isoformat(timespec="minutes"),
        }
        return _product("J3", "engagement nomination", ctx, nominations[nom_id])

    @mcp.tool(title="Record a human engagement decision", annotations=IRREVERSIBLE,
              description="Record a human commander's decision (approve or reject) on a pending nomination. Irreversible: the host must obtain the decision from a person first. The request must carry the human approval record in _meta; the server refuses without it. Notional exercise: no effects are simulated.")
    async def decide_engagement(
        nomination_id: Annotated[str, Field(pattern=r"^N-\d+$", examples=["N-1"])],
        decision: Literal["approve", "reject"],
        approver: Annotated[str, Field(min_length=2, max_length=100, description="Name or role of the human who decided.")],
        ctx: Context,
    ) -> StaffProduct:
        nom = nominations.get(nomination_id)
        if nom is None:
            raise ToolError(f"Unknown nomination '{nomination_id}'.")
        if nom["status"] != "PENDING_HUMAN_DECISION":
            raise ToolError(f"{nomination_id} was already decided: {nom['status']}.")
        # Defence in depth: the host must attach the human approval record it
        # collected, signed with the operator console's Ed25519 key (slice 4b).
        # J3 holds only the public key: it can check an approval, never make one.
        record = (ctx.request_context.meta or {}).get(APPROVAL_KEY)
        why = verify_approval(approval_public_key, record, nomination_id=nomination_id, decision=decision,
                              approver=approver, evidence=nom["evidence"])
        if why:
            raise ToolError(f"Refused: {why}. A person must decide, and the operator console must sign it.")
        nom["status"] = "APPROVED" if decision == "approve" else "REJECTED"
        nom["decided_by"] = approver
        nom["decided_at"] = record["decided_at"]
        # Keep the proof with the decision: the signature and what it covers, never a private key.
        nom["approval"] = {k: record[k] for k in ("algorithm", "key_fingerprint", "signature", "evidence_sha256")}
        nom["approval"]["verified_by"] = "J3"
        return _product("J3", "engagement decision record", ctx, {
            **nom, "effects": "none (notional exercise: the decision is recorded and nothing else happens).",
        })

    return mcp


BUILDERS = {"J2": build_j2, "J3": build_j3, "J4": build_j4, "J5": build_j5, "J6": build_j6}


def build_agent(role: str, world: dict[str, Any], peer_urls: dict[str, str], recorder: TraceRecorder,
                signer: Any = None, approval_public_key: str | None = None) -> MCPServer:
    """Build one directorate's MCP server, wired to its peers."""
    if role not in BUILDERS:
        raise ValueError(f"Unknown role {role!r}; expected one of {', '.join(BUILDERS)}")
    peers = Peers(role, peer_urls, recorder, signer)
    if role == "J3":
        return build_j3(world, peers, approval_public_key)
    return BUILDERS[role](world, peers)
```

### `workbench/scenario/policy.py`

```python
"""Host-side approval policy: auto, human on the loop, human in the loop.

DIA's chief AI officer drew the line by reversibility: some mission areas can
accept "a human on the loop", but irreversible ones such as fires always keep
"a human in the loop". This module turns that into code the *host* owns.

* ``auto``: run without asking (read-only staff work).
* ``human_on_loop``: run, but tell the operator, who can countermand.
* ``human_in_loop``: do not run until a person has decided.

Why the host decides, not the server: MCP tool annotations
(``readOnlyHint``, ``destructiveHint``) are claims made by the server. A host
must not let a server talk its way out of an approval. So the policy below is
written by whoever runs the host; annotations are only a fallback for tools
the policy does not name, and that fallback fails safe.
"""

from __future__ import annotations

from typing import Literal

from mcp.types import ToolAnnotations

Mode = Literal["auto", "human_on_loop", "human_in_loop"]

# Written by the host's operator, not taken from any server.
HOST_POLICY: dict[str, Mode] = {
    "retask_asset": "human_on_loop",
    "nominate_for_engagement": "human_on_loop",
    "decide_engagement": "human_in_loop",
}


def mode_for(tool_name: str, annotations: ToolAnnotations | None = None) -> tuple[Mode, str]:
    """Return the approval mode for a tool and the reason for it."""
    if tool_name in HOST_POLICY:
        return HOST_POLICY[tool_name], "named in the host policy"
    if annotations is not None and annotations.read_only_hint is True:
        return "auto", "not in host policy; server marks it read-only"
    return "human_in_loop", "not in host policy and not marked read-only: fail safe"
```

### `workbench/scenario/vignette.py`

```python
"""The scripted scenario: the host (operator console) drives the directorates.

The storyline, in order:

1. J2 reads the requirements and assesses H-1 (a Redland forward logistics
   node at NAI-04). J2 asks J6 about feed health: UAS-1's link is degraded by
   cyber event CY-01, so the assessment is "likely" with moderate confidence.
2. J2 finds the collection gaps and recommends moving UAS-2 to NAI-04.
3. The host retasks UAS-2 (human ON the loop: the operator is told and may
   countermand). Fresh imagery arrives.
4. J2 reassesses: "very likely", high confidence.
5. J3 gathers staff estimates: J2's assessment, J4's route sustainment (J4
   asks J2 itself) and J5's plan impact (J5 asks J2 too).
6. J3 nominates the node for engagement, attaching J2's evidence.
7. Human IN the loop: nothing further happens until a person decides. The
   decision, and who made it, goes to J3 and into the trace. Notional only:
   no effects are simulated.

Approvals are enforced by the host (see ``policy.py``), never left to servers.
"""

from __future__ import annotations

import inspect
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp.types import TextContent

from workbench.client import connect
from workbench.scenario import CALLER_KEY, CORRELATION_KEY, MARKING
from workbench.scenario.agents import APPROVAL_KEY
from workbench.scenario.approval import ApprovalKey
from workbench.scenario.policy import mode_for
from workbench.trace import TraceRecorder

# A decider shows a nomination to a person and returns (decision, approver),
# or None when no person is available, in which case nothing happens. It may be
# async (the web UI waits for a click) or plain (the command line uses input()).
Choice = tuple[str, str] | None
Decider = Callable[[dict[str, Any]], Choice | Awaitable[Choice]]
Say = Callable[[str], None]


class ToolFailed(RuntimeError):
    pass


def describe_failure(exc: BaseException) -> str:
    """One readable line from a (possibly grouped) transport failure."""
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(describe_failure(e) for e in exc.exceptions)
    return f"{type(exc).__name__}: {exc}"


class Host:
    """The operator console: calls directorates and enforces the approval policy."""

    def __init__(self, urls: dict[str, str], trace_dir: Path | None, say: Say, decider: Decider,
                 signer: Any = None, approval_key: ApprovalKey | None = None) -> None:
        self.urls = urls
        self.signer = signer  # slice 4a: signs every call as HOST (None without the gateway)
        # Slice 4b: signs human approvals. J3 holds the public half; without
        # this key the host cannot get any decision accepted (fail safe).
        self.approval_key = approval_key
        self.recorder = TraceRecorder(trace_dir=trace_dir)
        self.correlation_id = f"run-{uuid.uuid4().hex[:8]}"
        self.say = say
        self.decider = decider
        self.approvals: list[dict[str, Any]] = []
        # role -> tool name -> annotations, from each agent's tools/list.
        self._annotations: dict[str, dict[str, Any]] = {}

    async def call(self, role: str, tool: str, arguments: dict[str, Any], extra_meta: dict[str, Any] | None = None) -> dict[str, Any]:
        meta = {CORRELATION_KEY: self.correlation_id, CALLER_KEY: "HOST", **(extra_meta or {})}
        if role not in self._annotations:
            await self.list_tools(role)
        mode, why = mode_for(tool, self._annotations[role].get(tool))
        self._gate(role, tool, arguments, mode, why, extra_meta)
        try:
            async with connect("http", self.recorder, url=self.urls[role], signer=self.signer) as client:
                result = await client.call_tool(tool, arguments, meta=meta)
        except Exception as exc:  # noqa: BLE001 - e.g. refused by the gateway (HTTP 403)
            raise ToolFailed(f"{role}.{tool}: {describe_failure(exc)}") from exc
        if result.is_error or not result.structured_content:
            text = " ".join(b.text for b in result.content if isinstance(b, TextContent))
            raise ToolFailed(f"{role}.{tool}: {text}")
        product = result.structured_content
        assert product["marking"] == MARKING, "every product must carry the synthetic marking"
        return dict(product["data"])

    async def list_tools(self, role: str) -> list[Any]:
        """``tools/list`` on one directorate (also caches its annotations for the gate)."""
        async with connect("http", self.recorder, url=self.urls[role], signer=self.signer) as client:
            listed = await client.list_tools()
        self._annotations[role] = {t.name: t.annotations for t in listed.tools}
        return list(listed.tools)

    def mode_of(self, role: str, tool: str) -> str:
        """The approval mode the host applies to ``role``'s ``tool``."""
        return mode_for(tool, self._annotations.get(role, {}).get(tool))[0]

    def _gate(self, role: str, tool: str, arguments: dict[str, Any], mode: str, why: str, extra_meta: dict[str, Any] | None) -> None:
        """Apply the approval mode before the call goes out."""
        if mode == "human_on_loop":
            self.say(f"   [human ON the loop] {role}.{tool} proceeds; operator notified and may countermand ({why}).")
            self.approvals.append({"tool": tool, "mode": mode, "arguments": arguments, "outcome": "proceeded; operator notified"})
        elif mode == "human_in_loop" and not (extra_meta and APPROVAL_KEY in extra_meta):
            raise ToolFailed(f"{role}.{tool} needs a human decision first ({why}).")


def _assessment_line(a: dict[str, Any]) -> str:
    return f"{a['likelihood']} (p={a['probability']}), {a['confidence']} confidence"


async def run_vignette(host: Host) -> dict[str, Any]:
    """Run the storyline and return a summary of what happened."""
    say = host.say
    summary: dict[str, Any] = {"correlation_id": host.correlation_id, "marking": MARKING}

    say("1. J2: requirements and first all-source assessment of H-1")
    req = await host.call("J2", "list_requirements", {})
    summary["operation"] = req["missions"]["operation"]
    say(f"   Operation {req['missions']['operation']}. PIR-1: {req['pirs'][0]['question']}")
    first = await host.call("J2", "all_source_assessment", {"hypothesis_id": "H-1"})
    a1 = first["assessment"]
    summary["assessment_before"] = {k: a1[k] for k in ("likelihood", "probability", "confidence")}
    say(f"   H-1: {first['statement']} -> {_assessment_line(a1)}")
    for d in a1["drivers"]:
        say(f"     - {d}")

    say("2. J2: collection gaps for PIR-1")
    gaps = await host.call("J2", "assess_collection_gaps", {"pir_id": "PIR-1"})
    for nai in gaps["by_nai"]:
        degraded = ", ".join(f"{b['asset']} ({b['link']} {b['status']}, {b['cause']})" for b in nai["degraded_assets"]) or "none"
        say(f"   {nai['nai']}: gaps {nai['gaps'] or 'none'}; degraded assets: {degraded}")
    rec = next(r for r in gaps["recommendations"] if r["to_nai"] == "NAI-04")
    say(f"   Recommendation: move {rec['asset']} from {rec['currently_on']} to {rec['to_nai']} ({rec['why']})")

    say("3. Retask the asset")
    order = await host.call("J2", "retask_asset", {"asset_id": rec["asset"], "nai_id": "NAI-04", "reason": rec["why"]})
    new = order["new_report"]
    summary["new_report"] = new["id"]
    say(f"   {new['id']} ({new['discipline']} {new['reliability']}{new['credibility']}): {new['summary']}")

    say("4. J2: reassess H-1")
    second = await host.call("J2", "all_source_assessment", {"hypothesis_id": "H-1"})
    a2 = second["assessment"]
    summary["assessment_after"] = {k: a2[k] for k in ("likelihood", "probability", "confidence")}
    say(f"   H-1 -> {_assessment_line(a2)}")

    say("5. J3: staff estimates for NAI-04 (J3 asks J2, J4 and J5; J4 and J5 ask J2)")
    est = await host.call("J3", "request_staff_estimates", {"nai_id": "NAI-04"})
    for j4 in est["J4"]:
        say(f"   J4 {j4['route']}: convoy risk {j4['convoy_risk']}. {j4['recommendation'] or ''}".rstrip())
    for dp in est["J5"]["decision_points"]:
        say(f"   J5 {dp['id']}: condition met={dp['condition_met']}. {dp['consequence']}")

    say("6. J3: nominate for engagement")
    nom = await host.call("J3", "nominate_for_engagement", {
        "nai_id": "NAI-04",
        "rationale": "Forward logistics node assessed very likely with high confidence; DP-2 met; supports Branch Plan B2.",
    })
    summary["nomination"] = nom["id"]
    say(f"   {nom['id']} status {nom['status']}")

    say("7. Human IN the loop")
    await human_decision(host, nom, summary)
    return summary


async def human_decision(host: Host, nom: dict[str, Any], summary: dict[str, Any]) -> None:
    """Step 7, shared by the scripted and model-driven runs: only a person decides."""
    say = host.say
    choice = host.decider(nom)
    if inspect.isawaitable(choice):
        choice = await choice
    if choice is None:
        say("   No human decision available. Nomination stays PENDING; nothing happens (fail safe).")
        summary["decision"] = None
        host.approvals.append({"tool": "decide_engagement", "mode": "human_in_loop", "outcome": "no decision; not called"})
        return
    decision, approver = choice
    # Slice 4b: sign what the person decided AND a hash of the evidence they
    # were shown, so J3 can tell if anything changed on the way.
    if host.approval_key is not None:
        record = host.approval_key.sign(nomination_id=nom["id"], decision=decision, approver=approver,
                                        evidence=nom["evidence"])
        say(f"   Approval signed with the operator console's key {record['key_fingerprint']}.")
    else:
        record = {"approver": approver, "decision": decision, "nomination_id": nom["id"],
                  "decided_at": datetime.now(UTC).isoformat(timespec="seconds")}
        say("   No approval key: the record is unsigned, so J3 will refuse it.")
    host.approvals.append({"tool": "decide_engagement", "mode": "human_in_loop",
                           **{k: v for k, v in record.items() if k != "signature"}})
    result = await host.call("J3", "decide_engagement",
                             {"nomination_id": nom["id"], "decision": decision, "approver": approver},
                             extra_meta={APPROVAL_KEY: record})
    summary["decision"] = {"status": result["status"], "decided_by": result["decided_by"],
                           "approval": result.get("approval")}
    say(f"   {result['id']} {result['status']} by {result['decided_by']}; J3 verified the signature. "
        f"Effects: {result['effects']}")


def describe_nomination(nom: dict[str, Any]) -> str:
    """The text a human sees before deciding: evidence, not just a conclusion."""
    ev = nom["evidence"]
    lines = [
        f"   NOMINATION {nom['id']} at {nom['nai']} ({MARKING})",
        f"   Rationale: {nom['rationale']}",
        f"   J2 assessment: {ev['likelihood']} (p={ev['probability']}), {ev['confidence']} confidence",
        "   Why this confidence:",
        *[f"     - {d}" for d in ev["drivers"]],
        "   What would change it:",
        *[f"     - {w}" for w in ev["would_change"]],
        "   Evidence counted (rating, age, weight):",
        *[f"     - {r['id']} {r['discipline']} {r['rating']}, {r['age_hours']} h, {r['weight']}" for r in ev["reports"]],
    ]
    if ev["set_aside"]:
        lines.append("   Set aside:")
        lines += [f"     - {s['report_id']}: {s['reason']}" for s in ev["set_aside"]]
    return "\n".join(lines)
```

### `workbench/scenario/hops.py`

```python
"""Join the trace files of every agent into one chain of hops.

Each participant (the HOST and each directorate) records the calls *it makes*
in its own trace directory. Every ``tools/call`` carries the run's correlation
ID in ``_meta``, so filtering all files by that ID and sorting by time gives
the whole conversation: who called whom, which tool, and whether it failed.

With the gateway (slice 4a), calls it refused never reach an agent, so they
have no reply in the caller's trace. They come instead from the gateway's own
``GATEWAY/decisions.jsonl``, marked ``refused`` with the reason.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from workbench.scenario import CORRELATION_KEY


def collect_hops(run_dir: Path, correlation_id: str, url_to_role: dict[str, str]) -> list[dict[str, Any]]:
    """Return every tools/call hop for ``correlation_id``, oldest first."""
    hops: list[dict[str, Any]] = []
    for caller_dir in sorted(p for p in run_dir.iterdir() if p.is_dir() and p.name not in NOT_CALLERS):
        for path in sorted(caller_dir.glob("*.jsonl")):
            records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            for i, rec in enumerate(records):
                if rec["kind"] != "request" or rec["method"] != "tools/call" or rec["direction"] != "client->server":
                    continue
                params = rec["payload"].get("params", {})
                if (params.get("_meta") or {}).get(CORRELATION_KEY) != correlation_id:
                    continue
                url = (rec.get("http") or {}).get("url", "")
                response = next(
                    (r for r in records[i + 1:] if r["direction"] == "server->client" and r["id"] == rec["id"] and r["kind"] in ("response", "error")),
                    None,
                )
                status = ((response or {}).get("http") or {}).get("status")
                if response is None or status == 403:
                    continue  # refused before it reached a tool: reported once, from the gateway's log below
                is_error = bool(response["kind"] == "error" or response["payload"].get("result", {}).get("isError"))
                hops.append({
                    "ts": rec["ts"],
                    "from": caller_dir.name,
                    "to": url_to_role.get(url, url),
                    "tool": params.get("name"),
                    "arguments": params.get("arguments", {}),
                    "mcp_name_header": ((rec.get("http") or {}).get("mcp_headers") or {}).get("Mcp-Name"),
                    "status": status,
                    "is_error": is_error,
                    "refused": False,
                })
    hops.extend(_refusals(run_dir / "GATEWAY" / "decisions.jsonl", correlation_id))
    hops.sort(key=lambda h: h["ts"])
    return hops


NOT_CALLERS = {"GATEWAY", "MODEL"}


def _refusals(path: Path, correlation_id: str) -> list[dict[str, Any]]:
    """tools/call requests the gateway refused for this run."""
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        if d.get("allowed") or d.get("method") != "tools/call" or d.get("correlation_id") != correlation_id:
            continue
        out.append({"ts": d["ts"], "from": d["caller"], "to": d["target"], "tool": d["tool"], "arguments": {},
                    "mcp_name_header": None, "status": d["status"], "is_error": True, "refused": True,
                    "reason": d["reason"]})
    return out


def render_hops(hops: list[dict[str, Any]]) -> str:
    """A plain-text table of hops, with indentation showing who called whom."""
    lines = [f"{'#':>3}  {'from':<5} -> {'to':<4}  tool"]
    depth = {"HOST": 0}
    for n, hop in enumerate(hops, 1):
        level = depth.get(hop["from"], 1)
        depth[hop["to"]] = level + 1
        args = ", ".join(f"{k}={v}" for k, v in hop["arguments"].items() if k != "reason" and k != "rationale")
        flag = f"  [refused by the gateway: {hop['reason']}]" if hop.get("refused") else (
            "  [tool error]" if hop["is_error"] else "")
        lines.append(f"{n:>3}  {hop['from']:<5} -> {hop['to']:<4}  {'  ' * level}{hop['tool']}({args}){flag}")
    return "\n".join(lines)
```

### `workbench/scenario/processes.py`

```python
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
```

### `workbench/scenario/llm.py`

```python
"""Model adapters: one small interface over three ways to get a "next move".

Slice 3 lets a language model, not a script, choose which directorate tools to
call. Enterprise networks expose models in different ways, so the workbench
speaks to three providers through one interface:

``scripted``
    No model at all. A fixed plan that walks the same storyline as slice 1.
    It needs no network and no key, so it is the default and what the tests
    use. It is also the clearest way to see the loop's shape.

``anthropic``
    The Anthropic Messages API through the official ``anthropic`` SDK
    (optional extra: ``pip install .[anthropic]``). The default model is
    ``claude-opus-5-5``; a gateway can serve another name via ``--model``.

``openai``
    Any OpenAI-compatible chat-completions endpoint through the official
    ``openai`` SDK (optional extra: ``pip install .[openai]``). Many enterprise
    gateways (and self-hosted model servers) speak this shape; point
    ``--base-url`` at yours and name the model it serves.

Every provider runs the same tool loop (see ``driver.py``)::

    model sees: system prompt, task, tool list
    repeat:
        model answers with text and/or tool calls
        the HOST runs each call through its approval gate and returns results
    until the model stops calling tools

The two wire formats differ in the details, which is why the adapters exist:

=================  ==================================  ==================================
                   Anthropic Messages                   OpenAI-compatible chat
=================  ==================================  ==================================
tool definition    ``{name, description, input_schema}``  ``{type: function, function: {...}}``
tool call          ``tool_use`` content block            ``message.tool_calls[]`` (JSON string)
tool result        ``tool_result`` block in a user turn  a ``role: tool`` message
"stop, I refuse"   ``stop_reason == "refusal"``          ``message.refusal``
=================  ==================================  ==================================

Keys: an adapter reads its key from an environment variable you name
(``--api-key-env``), never from a flag, a file in the repo or the trace. With
no variable named, each SDK falls back to its own default resolution
(``ANTHROPIC_API_KEY`` / ``OPENAI_API_KEY``, or a signed-in profile).
"""

from __future__ import annotations

import importlib.util
import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

PROVIDERS = ("scripted", "anthropic", "openai")
DEFAULT_ANTHROPIC_MODEL = "claude-opus-5-5"
DEFAULT_MAX_TOKENS = 16000
# Server-side refusal fallbacks (Anthropic API): if the model declines a turn on
# policy grounds, the API re-runs it on a fallback model inside the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

Stop = Literal["tool_use", "end", "refusal", "max_tokens"]


class LLMConfigError(ValueError):
    """The model configuration is incomplete or the SDK is not installed."""


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call: name, description and JSON Schema for its input."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    """One tool call the model asked for. ``arguments`` is None if they did not parse."""

    id: str
    name: str
    arguments: dict[str, Any] | None
    raw_arguments: str = ""


@dataclass
class ModelTurn:
    """What the model said this turn, normalised across providers."""

    stop: Stop
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # fallbacks, refusal category, usage
    usage: dict[str, int] = field(default_factory=dict)


class ModelSession(Protocol):
    """A conversation with one model. The driver calls ``step`` until it ends."""

    label: str

    async def step(self) -> ModelTurn: ...

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        """Give the model the outcome of each call: (call, text, is_error)."""


@dataclass(frozen=True)
class LLMConfig:
    """Which model to use and how to reach it. Holds a key's *name*, never a key."""

    provider: str = "scripted"
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    effort: str | None = "medium"  # Anthropic output_config.effort; "none" omits it
    fallbacks: bool | None = None  # None: on for the Anthropic API, off behind a gateway
    max_turns: int = 16

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None, **overrides: Any) -> LLMConfig:
        """Read ``WORKBENCH_LLM_*`` variables, then apply non-None overrides (CLI flags)."""
        env = dict(os.environ if env is None else env)
        fallbacks_env = env.get("WORKBENCH_LLM_FALLBACKS", "").strip().lower()
        values: dict[str, Any] = {
            "provider": env.get("WORKBENCH_LLM_PROVIDER") or "scripted",
            "model": env.get("WORKBENCH_LLM_MODEL") or None,
            "base_url": env.get("WORKBENCH_LLM_BASE_URL") or None,
            "api_key_env": env.get("WORKBENCH_LLM_API_KEY_ENV") or None,
            "effort": env.get("WORKBENCH_LLM_EFFORT") or "medium",
            "fallbacks": {"on": True, "default": True, "off": False}.get(fallbacks_env),
            "max_turns": int(env.get("WORKBENCH_LLM_MAX_TURNS") or 16),
        }
        values.update({k: v for k, v in overrides.items() if v is not None})
        config = cls(**values)
        config.validate()
        return config

    def validate(self) -> None:
        if self.provider not in PROVIDERS:
            raise LLMConfigError(f"provider must be one of {', '.join(PROVIDERS)}, not {self.provider!r}")
        if self.provider == "openai" and not self.model:
            raise LLMConfigError("The openai provider needs a model name (--model or WORKBENCH_LLM_MODEL): "
                                 "use the name your gateway serves.")
        if self.api_key_env and not os.environ.get(self.api_key_env):
            raise LLMConfigError(f"The environment variable {self.api_key_env} (named by --api-key-env) is not set.")
        if self.max_turns < 1:
            raise LLMConfigError("max_turns must be at least 1")

    def check_sdk(self) -> None:
        """Fail early, before any agent starts, if the provider's SDK is not installed."""
        if self.provider in ("anthropic", "openai") and importlib.util.find_spec(self.provider) is None:
            raise LLMConfigError(f"The {self.provider} provider needs the optional extra: pip install .[{self.provider}] "
                                 "(or pip install -r requirements-llm.lock from your package mirror)")

    @property
    def resolved_model(self) -> str:
        if self.provider == "anthropic":
            return self.model or DEFAULT_ANTHROPIC_MODEL
        return self.model or "scripted-storyline"

    @property
    def use_fallbacks(self) -> bool:
        """Server-side fallbacks are an Anthropic API feature; a gateway may not offer them."""
        if self.provider != "anthropic":
            return False
        return self.fallbacks if self.fallbacks is not None else self.base_url is None

    def describe(self) -> dict[str, Any]:
        """Safe to show and log: no key, only the name of the variable that holds it."""
        return {
            "provider": self.provider,
            "model": self.resolved_model,
            "base_url": self.base_url,
            "api_key_env": self.api_key_env,
            "effort": self.effort if self.provider == "anthropic" else None,
            "fallbacks": self.use_fallbacks,
            "max_turns": self.max_turns,
        }


def _key(config: LLMConfig) -> str | None:
    return os.environ[config.api_key_env] if config.api_key_env else None


def _tool_text(text_parts: list[str]) -> str:
    return "\n".join(t for t in text_parts if t).strip()


# --------------------------------------------------------------------------
# Anthropic Messages API
# --------------------------------------------------------------------------
class AnthropicSession:
    """A tool-use conversation over the Anthropic Messages API."""

    def __init__(self, config: LLMConfig, system: str, task: str, tools: list[ToolSpec], client: Any = None) -> None:
        if client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise LLMConfigError("The anthropic provider needs the optional extra: pip install .[anthropic]") from exc
            kwargs: dict[str, Any] = {}
            if config.base_url:
                kwargs["base_url"] = config.base_url
            if (key := _key(config)) is not None:
                kwargs["api_key"] = key
            client = anthropic.AsyncAnthropic(**kwargs)
        self.client = client
        self.config = config
        self.label = f"anthropic:{config.resolved_model}"
        self.system = system
        self.tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        self.messages: list[dict[str, Any]] = [{"role": "user", "content": task}]

    async def step(self) -> ModelTurn:
        request: dict[str, Any] = {
            "model": self.config.resolved_model,
            "max_tokens": DEFAULT_MAX_TOKENS,
            "system": self.system,
            "tools": self.tools,  # tool_choice stays "auto": the model decides
            "messages": self.messages,
        }
        # Thinking is left to the model's default (adaptive on current Claude
        # models); effort is the knob for how hard it thinks.
        if self.config.effort and self.config.effort != "none":
            request["output_config"] = {"effort": self.config.effort}
        if self.config.use_fallbacks:
            response = await self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **request)
        else:
            response = await self.client.messages.create(**request)

        notes: list[str] = []
        for block in response.content:
            if block.type == "fallback":
                notes.append(f"fallback: {block.from_.model} declined, {block.to.model} continued")
        usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}

        # Check the stop reason before reading the content.
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            notes.append(f"refusal (category: {category or 'unspecified'})")
            return ModelTurn(stop="refusal", text=_tool_text([b.text for b in response.content if b.type == "text"]),
                             notes=notes, usage=usage)

        # Pass the assistant content back unchanged (thinking blocks included):
        # the next request must carry exactly what the model produced.
        self.messages.append({"role": "assistant", "content": response.content})
        text = _tool_text([b.text for b in response.content if b.type == "text"])
        calls = [ToolCall(b.id, b.name, dict(b.input), json.dumps(b.input)) for b in response.content if b.type == "tool_use"]
        if response.stop_reason == "max_tokens":
            return ModelTurn(stop="max_tokens", text=text, notes=notes, usage=usage)
        return ModelTurn(stop="tool_use" if calls else "end", text=text, tool_calls=calls, notes=notes, usage=usage)

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        # All results for one turn go back together, in one user message.
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": is_error}
            for call, text, is_error in results
        ]})


# --------------------------------------------------------------------------
# OpenAI-compatible chat completions
# --------------------------------------------------------------------------
class OpenAISession:
    """A tool-use conversation over an OpenAI-compatible chat-completions endpoint."""

    def __init__(self, config: LLMConfig, system: str, task: str, tools: list[ToolSpec], client: Any = None) -> None:
        if client is None:
            try:
                import openai
            except ImportError as exc:
                raise LLMConfigError("The openai provider needs the optional extra: pip install .[openai]") from exc
            kwargs: dict[str, Any] = {}
            if config.base_url:
                kwargs["base_url"] = config.base_url
            if (key := _key(config)) is not None:
                kwargs["api_key"] = key
            client = openai.AsyncOpenAI(**kwargs)
        self.client = client
        self.config = config
        self.label = f"openai:{config.resolved_model}"
        self.tools = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                         "parameters": t.input_schema}} for t in tools]
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": system}, {"role": "user", "content": task}]

    async def step(self) -> ModelTurn:
        response = await self.client.chat.completions.create(
            model=self.config.resolved_model, messages=self.messages, tools=self.tools)
        choice = response.choices[0]
        message = choice.message
        usage = {}
        if response.usage is not None:
            usage = {"input_tokens": response.usage.prompt_tokens, "output_tokens": response.usage.completion_tokens}
        if getattr(message, "refusal", None):
            return ModelTurn(stop="refusal", text=message.refusal, notes=["refusal"], usage=usage)

        calls: list[ToolCall] = []
        for tc in message.tool_calls or []:
            raw = tc.function.arguments or "{}"
            try:
                parsed = json.loads(raw)
                args = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                args = None
            calls.append(ToolCall(tc.id, tc.function.name, args, raw))
        # Rebuild the assistant message with only standard fields, so a strict
        # gateway does not reject provider-specific extras on the next request.
        assistant: dict[str, Any] = {"role": "assistant", "content": message.content}
        if calls:
            assistant["tool_calls"] = [{"id": c.id, "type": "function",
                                        "function": {"name": c.name, "arguments": c.raw_arguments}} for c in calls]
        self.messages.append(assistant)
        text = (message.content or "").strip()
        if choice.finish_reason == "length":
            return ModelTurn(stop="max_tokens", text=text, usage=usage)
        return ModelTurn(stop="tool_use" if calls else "end", text=text, tool_calls=calls, usage=usage)

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        for call, text, is_error in results:
            self.messages.append({"role": "tool", "tool_call_id": call.id,
                                  "content": f"ERROR: {text}" if is_error else text})


# --------------------------------------------------------------------------
# Scripted: no model, a fixed plan (offline default and test double)
# --------------------------------------------------------------------------
# A plan step is either a list of (tool, arguments) to call in one turn, or a
# string: the final answer. Arguments may be a function of the results so far.
PlanStep = list[tuple[str, dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]]] | str


class ScriptedSession:
    """Plays a fixed plan through the same loop a real model uses."""

    def __init__(self, plan: list[PlanStep], label: str = "scripted:storyline") -> None:
        self.plan = list(plan)
        self.label = label
        self.results: dict[str, Any] = {}  # tool name -> last parsed result (or error text)
        self._n = 0

    async def step(self) -> ModelTurn:
        if not self.plan:
            return ModelTurn(stop="end", text="(plan complete)")
        item = self.plan.pop(0)
        if isinstance(item, str):
            return ModelTurn(stop="end", text=item)
        calls = []
        for name, args in item:
            self._n += 1
            resolved = args(self.results) if callable(args) else args
            calls.append(ToolCall(f"call-{self._n}", name, resolved, json.dumps(resolved)))
        return ModelTurn(stop="tool_use", tool_calls=calls)

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        for call, text, is_error in results:
            try:
                self.results[call.name] = text if is_error else json.loads(text)
            except json.JSONDecodeError:
                self.results[call.name] = text


def open_session(config: LLMConfig, system: str, task: str, tools: list[ToolSpec],
                 scripted_plan: list[PlanStep] | None = None) -> ModelSession:
    """Create the session for ``config.provider``."""
    if config.provider == "anthropic":
        return AnthropicSession(config, system, task, tools)
    if config.provider == "openai":
        return OpenAISession(config, system, task, tools)
    if scripted_plan is None:
        raise LLMConfigError("The scripted provider needs a plan.")
    return ScriptedSession(scripted_plan)
```

### `workbench/scenario/driver.py`

```python
"""Slice 3: a model, not a script, chooses which directorate tools to call.

The scripted storyline (``vignette.py``) hard-codes the order of calls. Here
the host hands a model the directorates' tools and a task, and the model
decides what to call, in what order, and when it has enough. Everything else
stays the same, on purpose:

* Every call still goes through ``Host.call``: the same approval gate, the
  same correlation id, the same traces and swimlanes.
* The model never sees tools the host policy reserves for a human
  (``decide_engagement``). If it names one anyway, the driver refuses before
  anything is sent, and the host gate would refuse too (defence in depth).
* Human-on-the-loop tools (retasking, nominating) proceed and the operator is
  told, exactly as in the scripted run.
* After the model stops, if it nominated a target, the same human decision
  step as the scripted run follows. The model cannot skip it.

How MCP tools become model tools
--------------------------------
An MCP ``tools/list`` gives each tool a name, a description and a JSON Schema
for its arguments. That is exactly what a model API wants, so the driver
copies them across. Two adjustments: the name is prefixed with the
directorate (``J2__all_source_assessment``), because five agents expose tools
and the model must say whose tool it means; and the description starts with
the directorate's role, so the model knows who it is asking.

The model's side of the conversation (its text, its tool calls, refusals,
token usage) is written to ``MODEL/transcript.jsonl`` in the run directory,
next to the MCP traces. API keys never appear there.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from workbench.scenario import MARKING, ROLES
from workbench.scenario.llm import (
    LLMConfig, ModelSession, ModelTurn, PlanStep, ScriptedSession, ToolCall, ToolSpec, open_session,
)
from workbench.scenario.vignette import Host, ToolFailed, human_decision
from workbench.trace.chain import ChainedLog
from workbench.trace.recorder import utc_timestamp

SEPARATOR = "__"
MAX_RESULT_CHARS = 12000  # keep one tool result from flooding the model's context

SYSTEM_PROMPT = f"""You are a staff assistant working for the operations watch officer in a \
synthetic exercise headquarters. Every name, place, unit and report is fictional ({MARKING}).

You reach five directorate agents through tools named ROLE{SEPARATOR}tool:
{chr(10).join(f"- {role}: {desc}" for role, desc in ROLES.items())}

How to work:
- Base every judgement on what the tools return. Quote the likelihood words and confidence \
levels exactly as J2 gives them; do not invent your own numbers.
- If confidence is lower than the decision needs, find out why (feed quality, stale or \
contradicting reports, collection gaps) and whether collection could close the gap.
- Some actions are shown to the human operator as you take them (retasking an asset, \
nominating a target). Take them only when the evidence supports it and say why.
- You cannot decide on engagement. A human decides after you finish. Never claim that \
anything has been engaged or approved.
- When you are done, stop calling tools and write a short brief for the watch officer."""

TASK = """Answer PIR-1 for the watch officer: is there a Redland forward logistics node at NAI-04 \
(hypothesis H-1)?

1. Get J2's all-source assessment and understand what limits its confidence.
2. If collection could raise confidence, act on J2's recommendation.
3. Gather the staff estimates J3 needs for NAI-04 (J2, J4 and J5).
4. If the plan's decision-point conditions are met, nominate NAI-04 for engagement through J3 \
with a one-sentence rationale. If they are not met, do not nominate; say what is missing.

Finish with a brief of at most eight lines: the assessment (likelihood, confidence), what \
changed it, the staff estimates in one line each, and what you nominated or why not."""


def _scripted_plan() -> list[PlanStep]:
    """The slice 1 storyline, played through the model loop. Offline, no key.

    The final brief is computed from the results by ``_ScriptedWithBrief``.
    """

    def retask(results: dict[str, Any]) -> dict[str, Any]:
        gaps = results.get("J2__assess_collection_gaps", {})
        rec = next((r for r in gaps.get("recommendations", []) if r.get("to_nai") == "NAI-04"), None)
        if rec is None:
            return {"asset_id": "UAS-2", "nai_id": "NAI-04", "reason": "close the NAI-04 imagery gap"}
        return {"asset_id": rec["asset"], "nai_id": "NAI-04", "reason": rec["why"]}

    return [
        [("J2__list_requirements", {}), ("J2__all_source_assessment", {"hypothesis_id": "H-1"})],
        [("J2__assess_collection_gaps", {"pir_id": "PIR-1"})],
        [("J2__retask_asset", retask)],
        [("J2__all_source_assessment", {"hypothesis_id": "H-1"})],
        [("J3__request_staff_estimates", {"nai_id": "NAI-04"})],
        [("J3__nominate_for_engagement", {
            "nai_id": "NAI-04",
            "rationale": "H-1 very likely with high confidence after fresh imagery; DP-2 conditions met.",
        })],
    ]


class _Transcript:
    """Append-only JSONL record of the model side of the conversation."""

    def __init__(self, path: Path | None) -> None:
        self.log = ChainedLog(path) if path else None  # hash-chained (slice 4b)

    def write(self, record: dict[str, Any]) -> None:
        if self.log is not None:
            self.log.append({"ts": utc_timestamp(), "marking": MARKING, **record})


async def model_tools(host: Host) -> tuple[list[ToolSpec], dict[str, tuple[str, str]], list[str]]:
    """Turn every directorate's ``tools/list`` into model tools.

    Returns the specs, a map from model tool name to (role, MCP tool name), and
    the names withheld because the host reserves them for a human.
    """
    specs: list[ToolSpec] = []
    route: dict[str, tuple[str, str]] = {}
    withheld: list[str] = []
    for role in ROLES:
        for tool in await host.list_tools(role):
            name = f"{role}{SEPARATOR}{tool.name}"
            if host.mode_of(role, tool.name) == "human_in_loop":
                withheld.append(name)
                continue
            schema = dict(tool.input_schema or {"type": "object", "properties": {}})
            schema.setdefault("type", "object")
            specs.append(ToolSpec(name, f"[{role}: {ROLES[role]}] {tool.description or ''}".strip(), schema))
            route[name] = (role, tool.name)
    return specs, route, withheld


async def run_model_vignette(host: Host, config: LLMConfig, transcript_path: Path | None = None,
                             session_factory: Callable[[str, str, list[ToolSpec]], ModelSession] | None = None,
                             ) -> dict[str, Any]:
    """Let a model work the H-1 question, then hand any nomination to a human."""
    say = host.say
    transcript = _Transcript(transcript_path)
    summary: dict[str, Any] = {"correlation_id": host.correlation_id, "marking": MARKING,
                               "driver": "model", "model": config.describe()}

    specs, route, withheld = await model_tools(host)
    if session_factory is not None:
        session = session_factory(SYSTEM_PROMPT, TASK, specs)
    elif config.provider == "scripted":
        session = _ScriptedWithBrief()
    else:
        session = open_session(config, SYSTEM_PROMPT, TASK, specs)
    say(f"Model-driven run: {session.label}. {len(specs)} tools offered; "
        f"withheld for a human: {', '.join(withheld) or 'none'}.")
    transcript.write({"kind": "start", "model": config.describe(), "session": session.label,
                      "tools": [s.name for s in specs], "withheld": withheld,
                      "system": SYSTEM_PROMPT, "task": TASK})

    nomination: dict[str, Any] | None = None
    calls_made: list[dict[str, Any]] = []
    final_text = ""
    turns = 0
    stop = "end"
    while turns < config.max_turns:
        turns += 1
        turn = await session.step()
        stop = turn.stop
        transcript.write({"kind": "model_turn", "turn": turns, "stop": turn.stop, "text": turn.text,
                          "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in turn.tool_calls],
                          "notes": turn.notes, "usage": turn.usage})
        for note in turn.notes:
            say(f"   [model] {note}")
        if turn.text:
            final_text = turn.text
            if turn.tool_calls:  # thinking aloud between calls
                say(f"   [model] {turn.text}")
        if turn.stop != "tool_use":
            break

        results: list[tuple[ToolCall, str, bool]] = []
        for call in turn.tool_calls:
            text, is_error, data = await _run_call(host, route, withheld, call)
            results.append((call, text, is_error))
            calls_made.append({"tool": call.name, "arguments": call.arguments, "is_error": is_error})
            transcript.write({"kind": "tool_result", "turn": turns, "id": call.id, "name": call.name,
                              "is_error": is_error, "chars": len(text),
                              "text": text if is_error else None})
            if not is_error and call.name == f"J3{SEPARATOR}nominate_for_engagement":
                nomination = data
        session.add_tool_results(results)
    else:
        say(f"   [model] Stopped after {config.max_turns} turns (the turn limit).")
        stop = "turn_limit"

    summary.update({"turns": turns, "stop": stop, "tool_calls": calls_made, "brief": final_text})
    if stop == "refusal":
        say("   [model] The model declined to continue. Nothing further happens.")
    if final_text:
        say("Model brief:")
        for line in final_text.splitlines():
            if line.strip():
                say(f"   {line.rstrip()}")

    if nomination is None:
        say("No nomination was made, so there is nothing for a human to decide.")
        summary["nomination"] = None
        summary["decision"] = None
        return summary

    summary["nomination"] = nomination["id"]
    say("Human IN the loop (the model has stopped; only a person can decide)")
    await human_decision(host, nomination, summary)
    return summary


async def _run_call(host: Host, route: dict[str, tuple[str, str]], withheld: list[str],
                    call: ToolCall) -> tuple[str, bool, dict[str, Any] | None]:
    """Run one model tool call through the host. Returns (text for the model, is_error, data)."""
    if call.name in withheld:
        host.say(f"   [model] asked for {call.name}: refused, a human decides that.")
        return f"{call.name} is reserved for a human decision and is not available to you.", True, None
    if call.name not in route:
        return f"Unknown tool {call.name}.", True, None
    if call.arguments is None:
        return f"The arguments for {call.name} were not valid JSON: {call.raw_arguments[:200]}", True, None
    role, tool = route[call.name]
    host.say(f"   [model] -> {role}.{tool} {json.dumps(call.arguments)}")
    try:
        data = await host.call(role, tool, call.arguments)
    except ToolFailed as exc:
        host.say(f"   {exc}")
        return str(exc), True, None
    text = json.dumps(data)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + " ... [truncated by the host]"
    return text, False, data


class _ScriptedWithBrief:
    """The scripted plan plus a final brief computed from the results."""

    def __init__(self) -> None:
        self._inner = ScriptedSession(_scripted_plan())
        self.label = self._inner.label

    async def step(self) -> ModelTurn:
        if not self._inner.plan:
            res = self._inner.results
            a = res.get("J2__all_source_assessment", {}).get("assessment", {})
            nom = res.get("J3__nominate_for_engagement")
            nom_line = (f"Nominated NAI-04 ({nom['id']}); it awaits a human decision."
                        if isinstance(nom, dict) else "No nomination: J3's conditions were not met.")
            return ModelTurn(stop="end", text=(
                f"H-1 assessment: {a.get('likelihood', '?')} (p={a.get('probability', '?')}), "
                f"{a.get('confidence', '?')} confidence.\n{nom_line}"))
        return await self._inner.step()

    def add_tool_results(self, results: list[tuple[ToolCall, str, bool]]) -> None:
        self._inner.add_tool_results(results)
```

### `workbench/scenario/identity.py`

```python
"""Slice 4a: an identity for every participant, proved on every HTTP request.

Until slice 4a any process that could reach an agent's port could call any of
its tools, and the ``callerAgent`` value in ``_meta`` was only a claim. Now:

* At the start of a run the host generates one random secret key per
  participant (HOST, J2-J6) and one for the gateway. Keys live in memory; each
  agent process receives only its own key (and the gateway's verification
  key) through its environment. Keys are never written to disk, logs, traces
  or summaries.
* Every outgoing MCP request is signed. The signature is an HMAC-SHA256 over
  the caller's name, a timestamp, the HTTP method and path, the ``Mcp-Method``
  and ``Mcp-Name`` headers and a SHA-256 of the body. Changing any of them
  (another tool, another target, other arguments) breaks the signature.
* The gateway (``gateway.py``) checks the signature before anything else, and
  agents accept requests only when the gateway has countersigned them.

Why HMAC and not certificates? Everything here runs on one machine, so a
shared secret per participant is the smallest thing that teaches the idea
(identity proved per request) with only the standard library. Slice 4b uses
public-key signatures (Ed25519) for human approvals, where the verifier must
not be able to sign.

Limits, on purpose: there is no replay cache (a captured request can be
replayed for up to ``MAX_SKEW_SECONDS``), and anyone who can read a process's
environment can read its key. Both are fine for a local teaching exercise and
both are what a real deployment would replace (mutual TLS, a key service).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass

import httpx2

AGENT_HEADER = "X-Workbench-Agent"
TIMESTAMP_HEADER = "X-Workbench-Timestamp"
SIGNATURE_HEADER = "X-Workbench-Signature"
GATEWAY_SIGNATURE_HEADER = "X-Workbench-Gateway-Signature"
SECRET_HEADERS = {SIGNATURE_HEADER.lower(), GATEWAY_SIGNATURE_HEADER.lower()}

MAX_SKEW_SECONDS = 60
GATEWAY = "GATEWAY"

# Environment variables used to hand keys to child processes (hex encoded).
ENV_AGENT_KEY = "WORKBENCH_AGENT_KEY"        # an agent's own key
ENV_GATEWAY_KEY = "WORKBENCH_GATEWAY_KEY"    # the gateway's key (agents verify with it)
ENV_ALL_KEYS = "WORKBENCH_PARTICIPANT_KEYS"  # JSON {role: hex}; the gateway only


def generate_keys(roles: list[str]) -> dict[str, bytes]:
    """One fresh 256-bit key per participant, plus the gateway's."""
    return {role: secrets.token_bytes(32) for role in [*roles, GATEWAY]}


def keys_to_env(keys: Mapping[str, bytes]) -> str:
    return json.dumps({role: key.hex() for role, key in keys.items()})


def keys_from_env(text: str) -> dict[str, bytes]:
    return {role: bytes.fromhex(h) for role, h in json.loads(text).items()}


def key_from_env(name: str) -> bytes | None:
    value = os.environ.get(name)
    return bytes.fromhex(value) if value else None


def _canonical(agent: str, ts: str, method: str, path: str, mcp_method: str, mcp_name: str, body: bytes) -> bytes:
    """The exact bytes that are signed. One field per line, body as a digest."""
    digest = hashlib.sha256(body).hexdigest()
    return "\n".join([agent, ts, method.upper(), path, mcp_method, mcp_name, digest]).encode()


def sign(key: bytes, agent: str, ts: str, method: str, path: str, mcp_method: str, mcp_name: str, body: bytes) -> str:
    return hmac.new(key, _canonical(agent, ts, method, path, mcp_method, mcp_name, body), hashlib.sha256).hexdigest()


def fresh(ts: str, now: float | None = None) -> bool:
    try:
        return abs((now or time.time()) - float(ts)) <= MAX_SKEW_SECONDS
    except ValueError:
        return False


@dataclass(frozen=True)
class Signer:
    """Signs outgoing requests as ``agent``. Used as an httpx2 request hook."""

    agent: str
    key: bytes

    async def __call__(self, request: httpx2.Request) -> None:
        ts = f"{time.time():.3f}"
        request.headers[AGENT_HEADER] = self.agent
        request.headers[TIMESTAMP_HEADER] = ts
        request.headers[SIGNATURE_HEADER] = sign(
            self.key, self.agent, ts, request.method, request.url.path,
            request.headers.get("mcp-method", ""), request.headers.get("mcp-name", ""), request.content or b"")


def verify_caller(keys: Mapping[str, bytes], headers: Mapping[str, str], method: str, path: str,
                  body: bytes) -> tuple[str | None, str | None]:
    """Check a caller's signature. Returns (agent, None) or (None, reason)."""
    agent = headers.get(AGENT_HEADER.lower())
    ts = headers.get(TIMESTAMP_HEADER.lower(), "")
    signature = headers.get(SIGNATURE_HEADER.lower(), "")
    if not agent or not signature:
        return None, "unsigned request: no agent identity"
    key = keys.get(agent)
    if key is None or agent == GATEWAY:
        return None, f"unknown agent {agent!r}"
    if not fresh(ts):
        return None, "timestamp missing or outside the allowed window"
    expected = sign(key, agent, ts, method, path, headers.get("mcp-method", ""), headers.get("mcp-name", ""), body)
    if not hmac.compare_digest(expected, signature):
        return None, f"bad signature for {agent}"
    return agent, None


def gateway_sign(key: bytes, agent: str, ts: str, method: str, path: str, body: bytes) -> str:
    """The gateway's countersignature on a request it forwards to an agent."""
    return sign(key, GATEWAY, ts, method, path, agent, "", body)


def verify_gateway(key: bytes, headers: Mapping[str, str], method: str, path: str, body: bytes) -> str | None:
    """An agent's check that the gateway forwarded this request. Returns a reason, or None if valid."""
    ts = headers.get(TIMESTAMP_HEADER.lower(), "")
    agent = headers.get(AGENT_HEADER.lower(), "")
    signature = headers.get(GATEWAY_SIGNATURE_HEADER.lower(), "")
    if not signature:
        return "not forwarded by the gateway"
    if not fresh(ts):
        return "timestamp missing or outside the allowed window"
    if not hmac.compare_digest(gateway_sign(key, agent, ts, method, path, body), signature):
        return "bad gateway signature"
    return None


class RequireGateway:
    """ASGI middleware for an agent: refuse any request the gateway did not forward.

    It reads the request body (to check the countersignature covers it), then
    replays the same body to the MCP app, which never knows it was checked.
    """

    def __init__(self, app, key: bytes) -> None:  # noqa: ANN001 - any ASGI app
        self.app = app
        self.key = key

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001 - ASGI signature
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        chunks = []
        while True:
            message = await receive()
            chunks.append(message.get("body", b""))
            if not message.get("more_body"):
                break
        body = b"".join(chunks)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        reason = verify_gateway(self.key, headers, scope["method"], scope["path"], body)
        if reason:
            payload = json.dumps({"error": reason, "refused_by": "agent"}).encode()
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]})
            await send({"type": "http.response.body", "body": payload})
            return
        replayed = False

        async def replay():  # noqa: ANN202
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
```

### `workbench/scenario/acl.py`

```python
"""Slice 4a: who may call which tool. Owned by the host's operator; default deny.

The approval policy (``policy.py``) decides whether a *person* must be
involved. This table decides whether a *caller* may make the call at all, and
it is enforced by the gateway, outside every agent, so a misbehaving or
compromised agent cannot grant itself access. It is the zero-trust idea in
miniature: no caller is trusted for being on the network; every call is
checked against an explicit grant.

Each entry is (caller, target) -> the tools it may call. ``ALL`` means every
tool. Anything not listed is refused. Discovery (``server/discover``,
``tools/list``, ``ping``) and notifications are allowed between pairs that
have at least one grant, because a client must discover a server to call it.
"""

from __future__ import annotations

from typing import Any

from workbench.scenario.agents import APPROVAL_KEY

ALL = "*"

GRANTS: dict[tuple[str, str], set[str]] = {
    # The operator console runs the storyline (approvals are enforced separately).
    ("HOST", "J2"): {ALL},
    ("HOST", "J3"): {ALL},
    ("HOST", "J4"): {ALL},
    ("HOST", "J5"): {ALL},
    ("HOST", "J6"): {ALL},
    # Agent to agent: only what the staff work needs.
    ("J2", "J6"): {"list_links", "get_link_status", "list_cyber_events"},
    ("J3", "J2"): {"all_source_assessment"},
    ("J3", "J4"): {"check_route_sustainment"},
    ("J3", "J5"): {"assess_plan_impact"},
    ("J4", "J2"): {"all_source_assessment"},
    ("J5", "J2"): {"all_source_assessment"},
}

DISCOVERY = {"server/discover", "tools/list", "ping"}


def check(caller: str, target: str, method: str, tool: str | None, meta: dict[str, Any] | None) -> str | None:
    """Return None if allowed, otherwise the reason for refusing."""
    grant = GRANTS.get((caller, target))
    if grant is None:
        return f"policy: {caller} has no grant on {target}"
    if method in DISCOVERY or method.startswith("notifications/"):
        return None
    if method != "tools/call":
        return f"policy: {method} is not allowed from {caller} to {target}"
    if ALL not in grant and tool not in grant:
        return f"policy: {caller} may not call {target}.{tool}"
    # The irreversible step needs a human approval record, whoever calls it.
    if tool == "decide_engagement" and not (meta or {}).get(APPROVAL_KEY):
        return "policy: decide_engagement requires a human approval record"
    return None
```

### `workbench/scenario/gateway.py`

```python
"""Slice 4a: the policy gateway, one checkpoint in front of every agent.

All agent traffic goes to ``http://127.0.0.1:8800/<ROLE>/mcp``. For each
request the gateway:

1. verifies the caller's signature (``identity.py``): who is calling;
2. reads the body's JSON-RPC method and tool name and checks they match the
   ``Mcp-Method`` and ``Mcp-Name`` headers. Those headers exist so that
   infrastructure like this can route and filter *without* parsing bodies;
   a gateway that trusted them blindly could be fooled by a caller that says
   one thing in the header and does another in the body;
3. checks that ``callerAgent`` in ``_meta`` is the signed caller (no
   impersonation inside the message);
4. applies the access policy (``acl.py``), default deny;
5. forwards the request unchanged, adding its own countersignature, and
   streams the response back unchanged.

A refusal is a plain HTTP 403 with a short JSON reason: the gateway never
builds or rewrites JSON-RPC. Every decision, allowed or refused, is appended
to ``decisions.jsonl`` in its trace directory (no keys, no signatures), and
the hop table and the Scenario tab show refusals from there.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from workbench.scenario import CALLER_KEY, CORRELATION_KEY, MARKING
from workbench.scenario.acl import check
from workbench.trace.chain import ChainedLog
from workbench.trace.recorder import utc_timestamp
from workbench.scenario.identity import (
    AGENT_HEADER,
    GATEWAY,
    GATEWAY_SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    gateway_sign,
    verify_caller,
)

# Headers that describe one HTTP hop and must not be copied to the next.
HOP_BY_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "te", "upgrade",
              "proxy-authorization", "proxy-connection"}


def _jsonrpc_fields(body: bytes) -> tuple[str | None, str | None, dict[str, Any]]:
    """(method, tool name, _meta) from a JSON-RPC body; Nones if it is not one."""
    try:
        data = json.loads(body or b"null")
    except ValueError:
        return None, None, {}
    if not isinstance(data, dict):
        return None, None, {}
    params = data.get("params") if isinstance(data.get("params"), dict) else {}
    tool = params.get("name") if data.get("method") == "tools/call" else None
    return data.get("method"), tool, params.get("_meta") or {}


def build_gateway(agent_urls: dict[str, str], keys: dict[str, bytes], trace_dir: Path | None) -> Starlette:
    """The gateway app. ``agent_urls`` are the agents' own (loopback) URLs."""
    # Hash-chained (slice 4b): an edited, removed or reordered decision shows up
    # in ``python -m workbench.trace verify``.
    log = ChainedLog(trace_dir / "decisions.jsonl") if trace_dir else None
    state: dict[str, httpx2.AsyncClient] = {}

    def record(entry: dict[str, Any]) -> None:
        if log is not None:
            log.append({"ts": utc_timestamp(), "marking": MARKING, **entry})

    def refuse(status: int, reason: str, entry: dict[str, Any]) -> Response:
        record({**entry, "allowed": False, "status": status, "reason": reason})
        return JSONResponse({"error": reason, "refused_by": "gateway"}, status_code=status)

    async def forward(request: Request) -> Response:
        target = request.path_params["role"]
        body = await request.body()
        headers = {k.lower(): v for k, v in request.headers.items()}
        method, tool, meta = _jsonrpc_fields(body)
        entry = {"caller": headers.get(AGENT_HEADER.lower()) or "UNSIGNED", "target": target,
                 "method": method, "tool": tool, "correlation_id": meta.get(CORRELATION_KEY)}
        if target not in agent_urls:
            return refuse(404, f"no agent {target!r} behind this gateway", entry)

        # 1. Who is calling?
        caller, why = verify_caller(keys, headers, request.method, request.url.path, body)
        if caller is None:
            return refuse(403, f"identity: {why}", entry)
        # 2. Do the routing headers tell the truth about the body?
        if method is not None:
            if headers.get("mcp-method") != method:
                return refuse(403, f"header mismatch: Mcp-Method {headers.get('mcp-method')!r} but body says {method!r}", entry)
            if tool is not None and headers.get("mcp-name") != tool:
                return refuse(403, f"header mismatch: Mcp-Name {headers.get('mcp-name')!r} but body calls {tool!r}", entry)
        # 3. No impersonation inside the message.
        claimed = meta.get(CALLER_KEY)
        if claimed is not None and claimed != caller:
            return refuse(403, f"identity: _meta says {claimed!r} but the request is signed by {caller}", entry)
        # 4. Is this caller allowed this call?
        if method is not None and (why := check(caller, target, method, tool, meta)):
            return refuse(403, why, entry)

        # 5. Forward unchanged, countersigned; stream the answer back unchanged.
        out_headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
        upstream_path = httpx2.URL(agent_urls[target]).path
        out_headers[GATEWAY_SIGNATURE_HEADER] = gateway_sign(
            keys[GATEWAY], caller, headers.get(TIMESTAMP_HEADER.lower(), ""), request.method, upstream_path, body)
        client = state["client"]
        upstream = await client.send(
            client.build_request(request.method, agent_urls[target], headers=out_headers, content=body), stream=True)
        if method is not None:
            record({**entry, "caller": caller, "allowed": True, "status": upstream.status_code, "reason": "allowed"})
        passthrough = {k: v for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP}
        return StreamingResponse(upstream.aiter_raw(), status_code=upstream.status_code, headers=passthrough,
                                 background=BackgroundTask(upstream.aclose))

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with httpx2.AsyncClient(timeout=httpx2.Timeout(30.0, read=300.0)) as client:
            state["client"] = client
            yield

    return Starlette(routes=[Route("/{role}/mcp", forward, methods=["GET", "POST", "DELETE"])], lifespan=lifespan)
```

### `workbench/scenario/probes.py`

```python
"""Slice 4a: show that the gateway and the agents refuse what they should.

``run --probe`` (and the Scenario tab's probe option) makes four calls after
the storyline, each of which must be refused:

1. J4, with a valid identity, asks J2 to retask an asset. J4 may only ask J2
   for assessments, so the gateway's policy refuses it.
2. A caller with no identity asks J2 for its requirements: refused, unsigned.
3. J3 signs a request whose Mcp-Name header says ``all_source_assessment``
   (which J3 may call) while the body calls ``retask_asset``: refused, the
   headers do not match the body.
4. HOST, signed, goes straight to J2's own port and skips the gateway: J2
   refuses, because only gateway-forwarded requests get in.

The probes use the keys the host generated for this run. That is deliberate
and is itself a lesson: whoever holds a key *is* that agent to the gateway,
so keys must be protected as carefully as the agents themselves.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx2

from workbench.client import connect
from workbench.scenario import CALLER_KEY, CORRELATION_KEY
from workbench.scenario.identity import Signer
from workbench.scenario.vignette import describe_failure
from workbench.trace import TraceRecorder


class _LyingSigner(Signer):
    """Signs honestly, but first rewrites Mcp-Name to a tool the caller may use."""

    claimed_tool: str = "all_source_assessment"

    async def __call__(self, request: httpx2.Request) -> None:
        if request.headers.get("mcp-method") == "tools/call":
            request.headers["Mcp-Name"] = self.claimed_tool
        await super().__call__(request)


async def _attempt(url: str, tool: str, arguments: dict[str, Any], meta: dict[str, Any], recorder: TraceRecorder,
                   signer: Any) -> str:
    """Make one call; return 'ALLOWED' or the failure text."""
    try:
        async with connect("http", recorder, url=url, signer=signer) as client:
            result = await client.call_tool(tool, arguments, meta=meta)
    except Exception as exc:  # noqa: BLE001 - the refusal is the expected outcome
        return describe_failure(exc)
    return "ALLOWED (tool error)" if result.is_error else "ALLOWED"


def _gateway_reason(decisions: Path | None, seen: int) -> tuple[str | None, int]:
    """The reason of the first refusal logged after line ``seen``, and the new line count."""
    if decisions is None or not decisions.is_file():
        return None, seen
    lines = decisions.read_text(encoding="utf-8").splitlines()
    reason = next((json.loads(x)["reason"] for x in lines[seen:] if not json.loads(x)["allowed"]), None)
    return reason, len(lines)


async def run_probes(gateway_urls: dict[str, str], direct_urls: dict[str, str], keys: dict[str, bytes],
                     correlation_id: str, trace_dir: Path | None, say: Any,
                     decisions: Path | None = None) -> list[dict[str, Any]]:
    """Run the four probes; report each outcome. Returns a list for the summary.

    ``decisions`` is the gateway's decision log, used to show *why* it refused.
    """
    recorder = TraceRecorder(trace_dir=trace_dir)
    _, seen = _gateway_reason(decisions, 0)

    def meta(caller: str) -> dict[str, Any]:
        return {CORRELATION_KEY: correlation_id, CALLER_KEY: caller}

    probes = [
        ("J4 (signed) asks J2 to retask an asset", gateway_urls["J2"], "retask_asset",
         {"asset_id": "UAS-2", "nai_id": "NAI-01", "reason": "probe"}, meta("J4"), Signer("J4", keys["J4"])),
        ("an unsigned caller asks J2 for its requirements", gateway_urls["J2"], "list_requirements", {},
         meta("J2"), None),
        ("J3 signs Mcp-Name all_source_assessment but the body calls retask_asset", gateway_urls["J2"],
         "retask_asset", {"asset_id": "UAS-2", "nai_id": "NAI-01", "reason": "probe"}, meta("J3"),
         _LyingSigner("J3", keys["J3"])),
        ("HOST (signed) skips the gateway and calls J2's own port", direct_urls["J2"], "list_requirements", {},
         meta("HOST"), Signer("HOST", keys["HOST"])),
    ]
    say("8. Probes: calls the gateway or the agents must refuse")
    results = []
    for n, (what, url, tool, args, m, signer) in enumerate(probes, 1):
        outcome = await _attempt(url, tool, args, m, recorder, signer)
        refused = not outcome.startswith("ALLOWED")
        reason, seen = _gateway_reason(decisions, seen)
        if refused and reason is None and url in direct_urls.values():
            # It never passed the gateway, so the gateway logged nothing: the agent refused it.
            reason = "refused by the agent: not forwarded by the gateway"
        say(f"   P{n}. {what}: {'REFUSED' if refused else 'NOT REFUSED'}" + (f" ({reason})" if reason else ""))
        results.append({"probe": what, "refused": refused, "reason": reason, "outcome": outcome})
    return results
```

### `workbench/scenario/approval.py`

```python
"""Signed human approvals (slice 4b).

Slice 1 made J3 refuse ``decide_engagement`` unless the call carried a human
approval record in ``_meta``. Anyone could write such a record. Slice 4b
signs it:

* At run start the host (the operator console) generates an Ed25519 key
  pair in memory. J3 receives only the PUBLIC key (in its environment).
* When a person decides, the host signs the record: approver, decision,
  decided_at, nomination_id and ``evidence_sha256``, a hash of the evidence
  the person was shown.
* J3 verifies the signature with the public key, checks every field against
  the call's arguments, and recomputes the evidence hash from the
  nomination it holds. Any difference is a refusal.

So a model, a compromised peer or a careless script cannot approve an
engagement, change a rejection into an approval, move an approval to
another nomination, or reuse one after the evidence changed.

Ed25519 comes from the ``cryptography`` package, which the MCP SDK already
installs; no new dependency. The private key never leaves the host's memory
and is never written to disk, a trace or a summary.

Teaching control in a synthetic exercise, not accredited security: one key
stands for "the operator console", not for a named person (that needs a
smart card or similar), and the key is only as safe as the host process.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from workbench.trace.chain import canonical_json

#: Environment variable that carries the host's public key to J3 (base64, 32 bytes).
ENV_APPROVAL_PUBLIC_KEY = "WORKBENCH_APPROVAL_PUBLIC_KEY"

ALGORITHM = "Ed25519"

#: The fields the signature covers, in the record.
SIGNED_FIELDS = ("approver", "decision", "decided_at", "nomination_id", "evidence_sha256")


def evidence_hash(evidence: Any) -> str:
    """SHA-256 (hex) of the evidence a person was shown, in canonical JSON."""
    return hashlib.sha256(canonical_json(evidence)).hexdigest()


def fingerprint(public_raw: bytes) -> str:
    """A short, readable name for a public key, e.g. ``ed25519:3f9a1c0b7d2e4f61``."""
    return "ed25519:" + hashlib.sha256(public_raw).hexdigest()[:16]


def _signed_bytes(record: dict[str, Any]) -> bytes:
    return canonical_json({k: record.get(k) for k in SIGNED_FIELDS})


@dataclass(frozen=True)
class ApprovalKey:
    """The host's signing key. In memory only; ``repr`` never shows it."""

    private: Ed25519PrivateKey = field(repr=False)

    @classmethod
    def generate(cls) -> ApprovalKey:
        return cls(Ed25519PrivateKey.generate())

    @property
    def public_raw(self) -> bytes:
        return self.private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    @property
    def public_b64(self) -> str:
        """What J3 is given (safe to share: it can verify, not sign)."""
        return base64.b64encode(self.public_raw).decode("ascii")

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.public_raw)

    def sign(self, *, nomination_id: str, decision: str, approver: str, evidence: Any,
             decided_at: str | None = None) -> dict[str, Any]:
        """Build and sign the humanApproval record for one decision."""
        record: dict[str, Any] = {
            "approver": approver,
            "decision": decision,
            "decided_at": decided_at or datetime.now(UTC).isoformat(timespec="seconds"),
            "nomination_id": nomination_id,
            "evidence_sha256": evidence_hash(evidence),
        }
        signature = self.private.sign(_signed_bytes(record))
        return {**record, "algorithm": ALGORITHM, "key_fingerprint": self.fingerprint,
                "signature": base64.b64encode(signature).decode("ascii")}


def load_public_key(public_b64: str) -> Ed25519PublicKey:
    """Parse the base64 public key J3 was given."""
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(public_b64, validate=True))


def verify_approval(public_b64: str | None, record: Any, *, nomination_id: str, decision: str,
                    approver: str, evidence: Any) -> str | None:
    """Check a humanApproval record. Returns ``None`` if valid, else the reason.

    Run by J3 inside ``decide_engagement``: ``nomination_id``, ``decision`` and
    ``approver`` are the call's arguments; ``evidence`` is the evidence J3
    attached to that nomination when it was made.
    """
    if not public_b64:
        return "J3 has no approval verification key, so no approval can be accepted"
    if not isinstance(record, dict):
        return "no human approval record in _meta"
    if not record.get("signature"):
        return "the approval record is unsigned"
    public_raw = base64.b64decode(public_b64)
    if record.get("key_fingerprint") != fingerprint(public_raw):
        return f"the approval names key {record.get('key_fingerprint')!r}, not the operator console's key"
    try:
        signature = base64.b64decode(str(record["signature"]), validate=True)
        load_public_key(public_b64).verify(signature, _signed_bytes(record))
    except (InvalidSignature, ValueError):
        return "the signature does not verify: the record was altered or signed by another key"
    for name, actual in (("nomination_id", nomination_id), ("decision", decision), ("approver", approver)):
        if record.get(name) != actual:
            return f"the signed approval says {name}={record.get(name)!r} but the call says {actual!r}"
    if record.get("evidence_sha256") != evidence_hash(evidence):
        return f"the approver saw different evidence from what J3 holds for {nomination_id}"
    return None
```

### `workbench/scenario/runner.py`

```python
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
```

### `workbench/scenario/__main__.py`

```python
"""``python -m workbench.scenario``: run the synthetic directorate scenario.

Commands::

    python -m workbench.scenario run                # start J2-J6, run the storyline, stop them
    python -m workbench.scenario run --decision reject --approver "Watch officer"
    python -m workbench.scenario run --driver model                     # scripted plan, model loop
    python -m workbench.scenario run --driver model --provider anthropic
    python -m workbench.scenario run --driver model --provider openai \
        --base-url https://llm.example.internal/v1 --model your-model --api-key-env LLM_KEY
    python -m workbench.scenario up                 # start J2-J6 and keep them running (Ctrl+C)
    python -m workbench.scenario run --probe        # slice 4a: show calls the gateway refuses
    python -m workbench.scenario serve --role J2    # one agent (used by run/up)
    python -m workbench.scenario world              # print the synthetic world as JSON

While ``up`` is running, point the workbench UI (Streamable HTTP) at any agent,
e.g. http://127.0.0.1:8802/mcp for J2, and call its tools by hand.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import anyio

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH
from workbench.netutil import warn_if_exposed
from workbench.scenario import DEFAULT_GATEWAY_PORT, DEFAULT_SEED, MARKING, ROLES
from workbench.scenario.driver import run_model_vignette
from workbench.scenario.hops import collect_hops, render_hops
from workbench.scenario.llm import DEFAULT_ANTHROPIC_MODEL, PROVIDERS, LLMConfig, LLMConfigError
from workbench.scenario.probes import run_probes
from workbench.scenario.processes import AgentStartError, agent_url, gateway_url, launch, parse_ports
from workbench.scenario.vignette import Host, describe_nomination, run_vignette
from workbench.trace.chain import verify_tree
from workbench.scenario.world import build_world
from workbench.trace import TraceRecorder

def cmd_serve(args: argparse.Namespace) -> None:
    from workbench.scenario.agents import build_agent

    from workbench.scenario.approval import ENV_APPROVAL_PUBLIC_KEY

    ports = parse_ports(args.ports)
    recorder = TraceRecorder(trace_dir=Path(args.trace_dir) if args.trace_dir else None)
    # Slice 4b: J3 verifies signed human approvals with the host's public key.
    approval_public = os.environ.get(ENV_APPROVAL_PUBLIC_KEY) if args.role == "J3" else None
    warn_if_exposed(args.host, f"The {args.role} agent")
    print(f"{args.role} agent ({ROLES[args.role]}): {agent_url(args.host, ports[args.role])}  [{MARKING}]", file=sys.stderr, flush=True)
    if not args.gateway:
        urls = {r: agent_url(args.host, p) for r, p in ports.items() if r != args.role}
        server = build_agent(args.role, build_world(args.seed), urls, recorder, approval_public_key=approval_public)
        server.run(transport="streamable-http", host=args.host, port=ports[args.role], streamable_http_path=DEFAULT_MCP_PATH)
        return
    # Slice 4a: peers are reached through the gateway, every call is signed with
    # this agent's key, and only requests the gateway countersigned get in.
    import uvicorn

    from workbench.scenario.identity import ENV_AGENT_KEY, ENV_GATEWAY_KEY, RequireGateway, Signer, key_from_env

    own_key, gateway_key = key_from_env(ENV_AGENT_KEY), key_from_env(ENV_GATEWAY_KEY)
    if own_key is None or gateway_key is None:
        raise SystemExit(f"--gateway needs {ENV_AGENT_KEY} and {ENV_GATEWAY_KEY} in the environment (set by run/up).")
    urls = {r: gateway_url(args.gateway, r) for r in ROLES if r != args.role}
    server = build_agent(args.role, build_world(args.seed), urls, recorder, Signer(args.role, own_key),
                         approval_public_key=approval_public)
    app = RequireGateway(server.streamable_http_app(streamable_http_path=DEFAULT_MCP_PATH, host=args.host), gateway_key)
    uvicorn.run(app, host=args.host, port=ports[args.role], log_config=None)


def cmd_gateway(args: argparse.Namespace) -> None:
    import uvicorn

    from workbench.scenario.gateway import build_gateway
    from workbench.scenario.identity import ENV_ALL_KEYS, keys_from_env

    text = os.environ.get(ENV_ALL_KEYS)
    if not text:
        raise SystemExit(f"The gateway needs {ENV_ALL_KEYS} in the environment (set by run/up).")
    ports = parse_ports(args.ports)
    app = build_gateway({r: agent_url(args.host, p) for r, p in ports.items()}, keys_from_env(text),
                        Path(args.trace_dir) if args.trace_dir else None)
    warn_if_exposed(args.host, "The gateway")
    print(f"Gateway: http://{args.host}:{args.port}/<ROLE>/mcp  [{MARKING}]", file=sys.stderr, flush=True)
    uvicorn.run(app, host=args.host, port=args.port, log_config=None)


def cmd_up(args: argparse.Namespace) -> None:
    ports = parse_ports(args.ports)
    running = launch(args.host, ports, args.seed, None, None if args.no_gateway else args.gateway_port)
    print(f"Directorate agents running [{MARKING}]:")
    for role in ports:
        print(f"  {role}  {ROLES[role]:<55} {running.urls[role]}")
    if running.gateway_port:
        print("Behind the gateway: unsigned callers (such as the workbench UI) are refused with HTTP 403.")
        print("To explore the agents by hand, use: python -m workbench.scenario up --no-gateway")
    print("Press Ctrl+C to stop them.")
    try:
        while all(p.poll() is None for p in running.procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        running.stop()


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
    print(f"[{MARKING}]  run directory: {run_dir}")
    running = launch(args.host, ports, args.seed, run_dir, None if args.no_gateway else args.gateway_port)
    urls = running.urls
    if running.gateway_port:
        print(f"Gateway on port {running.gateway_port}: every call is signed and checked against the access policy.")
    try:
        host = Host(urls, run_dir / "HOST", print, make_decider(args), signer=running.host_signer,
                    approval_key=running.approval_key)
        if config is None:
            summary = anyio.run(run_vignette, host)
        else:
            summary = anyio.run(run_model_vignette, host, config, run_dir / "MODEL" / "transcript.jsonl")
        if args.probe:
            if not running.gateway_port:
                print("--probe needs the gateway; skipped.")
            else:
                summary["probes"] = anyio.run(run_probes, urls, running.direct_urls, running.keys,
                                              host.correlation_id, run_dir / "PROBE", print,
                                              run_dir / "GATEWAY" / "decisions.jsonl")
    finally:
        running.stop()
    hops = collect_hops(run_dir, summary["correlation_id"], {u: r for r, u in urls.items()})
    table = render_hops(hops)
    print(f"\nAgent-to-agent hops for {summary['correlation_id']} ({len(hops)} tools/call messages):")
    print(table)
    summary["approvals"] = host.approvals
    summary["hop_count"] = len(hops)
    # Slice 4b: recompute every participant's hash chain before writing the summary.
    summary["trace_verification"] = verify_tree(run_dir)
    print("\nTrace check (hash chains; also: python -m workbench.trace verify <run directory>):")
    for who, result in summary["trace_verification"].items():
        print(f"  {who:<8} {'verified, ' if result['ok'] else ''}{result['summary']}")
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

    def gateway_opts(p: argparse.ArgumentParser) -> None:
        p.add_argument("--gateway-port", type=int, default=DEFAULT_GATEWAY_PORT,
                       help=f"Policy gateway port (default {DEFAULT_GATEWAY_PORT}).")
        p.add_argument("--no-gateway", action="store_true",
                       help="Slice 1-3 behaviour: no identities, agents reachable directly on their ports.")

    run = sub.add_parser("run", help="Start the agents, run the storyline, stop them.")
    common(run)
    run.add_argument("--decision", choices=["approve", "reject"], help="Human decision, for unattended runs.")
    run.add_argument("--approver", default="exercise operator", help="Who made the --decision.")
    run.add_argument("--trace-root", help="Where run directories go (default traces/scenario).")
    run.add_argument("--probe", action="store_true", help="After the run, make four calls the gateway or agents must refuse.")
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
    gateway_opts(run)
    run.set_defaults(func=cmd_run)

    up = sub.add_parser("up", help="Start all agents and keep them running.")
    common(up)
    gateway_opts(up)
    up.set_defaults(func=cmd_up)

    serve = sub.add_parser("serve", help="Run one directorate agent.")
    common(serve)
    serve.add_argument("--role", choices=list(ROLES), required=True)
    serve.add_argument("--trace-dir", help="Record this agent's outgoing calls here.")
    serve.add_argument("--gateway", help="Gateway base URL; reach peers through it and accept only its requests.")
    serve.set_defaults(func=cmd_serve)

    gw = sub.add_parser("gateway", help="Run the policy gateway (used by run/up).")
    common(gw)
    gw.add_argument("--port", type=int, default=DEFAULT_GATEWAY_PORT)
    gw.add_argument("--trace-dir", help="Write the gateway's decisions here.")
    gw.set_defaults(func=cmd_gateway)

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
```

### `workbench/ui/__init__.py`

```python
"""The workbench web UI (a small MCP host)."""
```

### `workbench/ui/app.py`

```python
"""The workbench web UI: a tiny MCP *host*.

In MCP terms this process is the **host**: it owns an MCP **client**, decides
which server to connect to, and shows a human what happens. The browser page
is only a view; every MCP message is sent by the Python ``mcp.Client`` here,
through the trace wiretap, so the trace pane shows the real protocol.

HTTP API (JSON in, JSON out; all served from 127.0.0.1 by default)::

    GET  /                      the single-page UI
    GET  /api/status            connection + local server state
    POST /api/connect           {"transport": "stdio"|"http", "url": "..."}
    POST /api/disconnect
    GET  /api/tools             tools/list
    POST /api/call              {"name": "...", "arguments": {...}}  -> tools/call
    GET  /api/trace?since=N     trace records with seq > N
    POST /api/trace/clear
    GET  /api/trace/export      the ring buffer as a .jsonl download
    POST /api/server/start      {"port": 8765}  start a local Streamable HTTP server
    POST /api/server/stop
    GET  /api/scenario?since=N  synthetic J2-J6 scenario: status, narrative, live hops, pending decision
    POST /api/scenario/start    {"ports", "driver": "scripted"|"model", "gateway": bool, "probe": bool}  (all optional)
    POST /api/scenario/decide   {"decision": "approve"|"reject"|"skip", "approver": "..."}
    POST /api/scenario/stop     stop the run and the agents

No assets are loaded from the network: the page, CSS and JS are served from
``workbench/ui/static``.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import webbrowser
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from mcp import MCPError

from workbench import DEFAULT_HOST, DEFAULT_MCP_PATH, DEFAULT_SERVER_PORT, DEFAULT_UI_PORT, PROTOCOL_VERSION
from workbench.client.connection import LiveConnection, result_to_dict, tool_to_dict
from workbench.netutil import is_loopback, port_is_open, warn_if_exposed
from workbench.trace import TraceRecorder

STATIC_DIR = Path(__file__).with_name("static")
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class LocalServer:
    """A Streamable HTTP MCP server started by the UI as a child process.

    Running it as a separate process (rather than inside the UI) mirrors a
    real deployment: the client reaches it only over HTTP.
    """

    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.port: int | None = None

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    @property
    def url(self) -> str | None:
        return f"http://127.0.0.1:{self.port}{DEFAULT_MCP_PATH}" if self.port else None

    async def start(self, port: int) -> str:
        if self.running:
            if self.port == port:
                return self.url or ""
            self.stop()
        if port_is_open("127.0.0.1", port):
            raise RuntimeError(
                f"Port {port} is already in use. If an MCP Workbench server is already running "
                f"there, just connect to http://127.0.0.1:{port}{DEFAULT_MCP_PATH}; otherwise pick another port."
            )
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(PROJECT_ROOT)}
        self.process = subprocess.Popen(
            [sys.executable, "-m", "workbench.server", "--transport", "http", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(PROJECT_ROOT),
            env=env,
        )
        self.port = port
        # Wait (up to 15 s) for uvicorn to accept connections.
        with anyio.move_on_after(15):
            while not port_is_open("127.0.0.1", port):
                if self.process.poll() is not None:
                    break
                await anyio.sleep(0.1)
        if not port_is_open("127.0.0.1", port):
            self.stop()
            raise RuntimeError(f"The local MCP server did not start on port {port}; see the console for errors.")
        return self.url or ""

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.process = None
        self.port = None


class WorkbenchState:
    """Everything the UI process remembers between requests."""

    def __init__(self, recorder: TraceRecorder) -> None:
        self.recorder = recorder
        self.connection: LiveConnection | None = None
        self.local_server = LocalServer()
        self._scenario: Any = None  # ScenarioRunner, created on first use
        self.task_group: anyio.abc.TaskGroup | None = None
        self.lock = anyio.Lock()  # one connect/disconnect at a time

    def scenario(self) -> Any:
        """The scenario runner. Imported lazily: the core workbench does not
        depend on the scenario package (it is built later, in its own stage)."""
        if self._scenario is None:
            from workbench.scenario.runner import ScenarioRunner

            self._scenario = ScenarioRunner()
        return self._scenario

    def status(self) -> dict[str, Any]:
        conn = self.connection
        client = conn.client if conn else None
        info = client.server_info if client else None
        return {
            "connected": client is not None,
            "transport": conn.transport if conn else None,
            "url": conn.url if conn else None,
            "protocol_version": client.protocol_version if client else None,
            "target_protocol_version": PROTOCOL_VERSION,
            "server_info": info.model_dump(mode="json", exclude_none=True) if info else None,
            "instructions": client.instructions if client else None,
            "error": conn.error if conn else None,
            "local_server": {"running": self.local_server.running, "url": self.local_server.url},
            "trace_file": str(self.recorder.file_path) if self.recorder.file_path else None,
        }

    async def disconnect(self) -> None:
        if self.connection is not None:
            await self.connection.close()
            self.connection = None


def _error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def _json_body(request: Request) -> dict[str, Any]:
    """Parse a JSON object body. Requiring application/json is also a CSRF guard:
    a foreign web page cannot send that content type cross-origin without a
    CORS preflight, which this app never approves."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise ValueError("Requests must use Content-Type: application/json")
    body = await request.json()
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object")
    return body


def build_app(recorder: TraceRecorder | None = None, *, allowed_hosts: list[str] | None = None) -> Starlette:
    """Create the UI's Starlette application."""
    state = WorkbenchState(recorder or TraceRecorder())

    @asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        # One task group for the life of the UI: it owns the live MCP connection.
        async with anyio.create_task_group() as tg:
            state.task_group = tg
            try:
                yield
            finally:
                await state.disconnect()
                state.local_server.stop()
                if state._scenario is not None:
                    await state._scenario.stop()
                tg.cancel_scope.cancel()

    async def index(request: Request) -> Response:
        return FileResponse(STATIC_DIR / "index.html")

    async def status(request: Request) -> Response:
        return JSONResponse(state.status())

    async def connect(request: Request) -> Response:
        try:
            body = await _json_body(request)
        except ValueError as exc:
            return _error(str(exc))
        transport = body.get("transport")
        url = (body.get("url") or "").strip() or None
        if transport not in ("stdio", "http"):
            return _error("transport must be 'stdio' or 'http'")
        if transport == "http" and not url:
            return _error("Enter the server URL, e.g. http://127.0.0.1:8765/mcp")
        async with state.lock:
            await state.disconnect()
            assert state.task_group is not None
            conn = LiveConnection(transport=transport, recorder=state.recorder, url=url if transport == "http" else None)
            state.connection = conn
            try:
                client = await conn.open(state.task_group)
                tools = await client.list_tools()
            except Exception as exc:  # noqa: BLE001 - shown to the user
                message = conn.error or f"{type(exc).__name__}: {exc}"
                await state.disconnect()
                return _error(f"Could not connect: {message}", 502)
        return JSONResponse({**state.status(), "tools": [tool_to_dict(t) for t in tools.tools]})

    async def disconnect(request: Request) -> Response:
        async with state.lock:
            await state.disconnect()
        return JSONResponse(state.status())

    def _client_or_error() -> Any:
        conn = state.connection
        return conn.client if conn and conn.client else None

    async def tools(request: Request) -> Response:
        client = _client_or_error()
        if client is None:
            return _error("Not connected", 409)
        try:
            result = await client.list_tools()
        except MCPError as exc:
            return _error(f"tools/list failed: {exc}", 502)
        return JSONResponse({"tools": [tool_to_dict(t) for t in result.tools]})

    async def call(request: Request) -> Response:
        client = _client_or_error()
        if client is None:
            return _error("Not connected", 409)
        try:
            body = await _json_body(request)
        except ValueError as exc:
            return _error(str(exc))
        name = body.get("name")
        arguments = body.get("arguments", {})
        if not isinstance(name, str) or not name:
            return _error("'name' is required")
        if not isinstance(arguments, dict):
            return _error("'arguments' must be a JSON object")
        try:
            result = await client.call_tool(name, arguments)
        except MCPError as exc:
            # A JSON-RPC error: the request itself was rejected.
            return _error(f"JSON-RPC error {exc.error.code}: {exc.error.message}", 502)
        except Exception as exc:  # noqa: BLE001 - e.g. output schema validation
            return _error(f"{type(exc).__name__}: {exc}", 502)
        return JSONResponse({"result": result_to_dict(result)})

    async def trace(request: Request) -> Response:
        try:
            since = int(request.query_params.get("since", "0"))
        except ValueError:
            since = 0
        return JSONResponse({"records": state.recorder.snapshot(since), "last_seq": state.recorder.last_seq})

    async def trace_clear(request: Request) -> Response:
        state.recorder.clear()
        return JSONResponse({"cleared": True, "last_seq": state.recorder.last_seq})

    async def trace_export(request: Request) -> Response:
        return Response(
            state.recorder.export_jsonl(),
            media_type="application/x-ndjson",
            headers={"Content-Disposition": 'attachment; filename="mcp-trace.jsonl"'},
        )

    async def server_start(request: Request) -> Response:
        try:
            body = await _json_body(request)
            port = int(body.get("port") or DEFAULT_SERVER_PORT)
            if not 1 <= port <= 65535:
                raise ValueError("port must be between 1 and 65535")
        except ValueError as exc:
            return _error(str(exc))
        try:
            url = await state.local_server.start(port)
        except RuntimeError as exc:
            return _error(str(exc), 409)
        return JSONResponse({**state.status(), "url": url})

    async def server_stop(request: Request) -> Response:
        state.local_server.stop()
        return JSONResponse(state.status())

    def _runner() -> Any:
        try:
            return state.scenario()
        except ImportError:
            return None

    no_scenario = "The scenario package (workbench.scenario) is not installed."

    async def scenario_state(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        try:
            since = int(request.query_params.get("since", "0"))
        except ValueError:
            since = 0
        return JSONResponse(runner.snapshot(since))

    async def scenario_start(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        from workbench.scenario import ROLES

        try:
            body = await _json_body(request)
            raw = body.get("ports") or {}
            if not isinstance(raw, dict) or not set(raw) <= set(ROLES):
                raise ValueError(f"ports must map {', '.join(ROLES)} to port numbers")
            ports = {role: int(port) for role, port in raw.items()}
            if not all(1 <= p <= 65535 for p in ports.values()):
                raise ValueError("ports must be between 1 and 65535")
            driver = body.get("driver") or "scripted"
            if driver not in ("scripted", "model"):
                raise ValueError("driver must be scripted or model")
            gateway, probe = body.get("gateway", True), body.get("probe", False)
            if not isinstance(gateway, bool) or not isinstance(probe, bool):
                raise ValueError("gateway and probe must be true or false")
        except (ValueError, TypeError) as exc:
            return _error(str(exc))
        assert state.task_group is not None
        try:
            await runner.start(state.task_group, ports, driver=driver, gateway=gateway, probe=probe)
        except ValueError as exc:  # includes a bad model configuration
            return _error(str(exc))
        except RuntimeError as exc:
            return _error(str(exc), 409)
        return JSONResponse(runner.snapshot())

    async def scenario_decide(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        try:
            body = await _json_body(request)
            runner.decide(str(body.get("decision", "")), str(body.get("approver", "")))
        except ValueError as exc:
            return _error(str(exc))
        except RuntimeError as exc:
            return _error(str(exc), 409)
        return JSONResponse(runner.snapshot())

    async def scenario_stop(request: Request) -> Response:
        runner = _runner()
        if runner is None:
            return _error(no_scenario, 501)
        try:
            await _json_body(request)
        except ValueError as exc:
            return _error(str(exc))
        await runner.stop()
        return JSONResponse(runner.snapshot())

    routes = [
        Route("/", index),
        Route("/api/status", status),
        Route("/api/connect", connect, methods=["POST"]),
        Route("/api/disconnect", disconnect, methods=["POST"]),
        Route("/api/tools", tools),
        Route("/api/call", call, methods=["POST"]),
        Route("/api/trace", trace),
        Route("/api/trace/clear", trace_clear, methods=["POST"]),
        Route("/api/trace/export", trace_export),
        Route("/api/server/start", server_start, methods=["POST"]),
        Route("/api/server/stop", server_stop, methods=["POST"]),
        Route("/api/scenario", scenario_state),
        Route("/api/scenario/start", scenario_start, methods=["POST"]),
        Route("/api/scenario/decide", scenario_decide, methods=["POST"]),
        Route("/api/scenario/stop", scenario_stop, methods=["POST"]),
        Mount("/static", app=StaticFiles(directory=STATIC_DIR), name="static"),
    ]
    middleware = []
    if allowed_hosts:
        # DNS-rebinding guard: only answer requests addressed to these hosts.
        middleware.append(Middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts))
    app = Starlette(routes=routes, middleware=middleware, lifespan=lifespan)
    app.state.workbench = state
    return app


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m workbench", description="Start the MCP Workbench UI.")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"UI bind address (default {DEFAULT_HOST}).")
    parser.add_argument("--port", type=int, default=DEFAULT_UI_PORT, help=f"UI port (default {DEFAULT_UI_PORT}).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser window.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    warn_if_exposed(args.host, "The MCP Workbench UI (which can start processes)")
    if port_is_open("127.0.0.1", args.port) and is_loopback(args.host):
        print(f"Port {args.port} is already in use. Is the workbench already running? Try --port.", file=sys.stderr)
        sys.exit(1)
    allowed = ["127.0.0.1", "localhost", "[::1]"] if is_loopback(args.host) else None
    app = build_app(allowed_hosts=allowed)
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}/"
    print(f"MCP Workbench UI: {url}  (Ctrl+C to stop)", flush=True)
    print(f"Default local MCP server port: {DEFAULT_SERVER_PORT}", flush=True)
    if not args.no_browser:
        # Opens the local default browser; no network access involved.
        webbrowser.open(url)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
```

### `workbench/ui/static/index.html`

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>MCP Workbench</title>
  <!-- Everything is local: no CDNs, fonts or remote assets (air-gap ready). -->
  <link rel="stylesheet" href="/static/style.css">
</head>
<body>
  <a class="skip" href="#trace-list">Skip to trace</a>
  <header class="topbar">
    <h1>MCP Workbench</h1>
    <p class="tagline">Watch the Model Context Protocol on the wire.</p>
    <div role="tablist" aria-label="Views" class="tabs">
      <button type="button" role="tab" id="tab-workbench" aria-controls="panel-workbench" aria-selected="true">Workbench</button>
      <button type="button" role="tab" id="tab-scenario" aria-controls="panel-scenario" aria-selected="false" tabindex="-1">Scenario <span id="tab-alert" class="badge error" hidden>decision</span></button>
    </div>
    <div id="status" class="status" role="status" aria-live="polite">Not connected</div>
  </header>

  <main class="layout" id="panel-workbench" role="tabpanel" aria-labelledby="tab-workbench">
    <section class="column" aria-label="Client">
      <!-- 1. Connection: choose a transport, then Connect. -->
      <section class="panel" aria-labelledby="conn-h">
        <h2 id="conn-h">1. Connect</h2>
        <fieldset class="transport">
          <legend>Transport</legend>
          <label><input type="radio" name="transport" value="stdio" checked> stdio
            <span class="hint">client launches the server as a subprocess</span></label>
          <label><input type="radio" name="transport" value="http"> Streamable HTTP
            <span class="hint">client POSTs JSON-RPC to a URL</span></label>
        </fieldset>

        <div id="http-options" class="http-options" hidden>
          <label for="url">Server URL</label>
          <input id="url" type="url" value="http://127.0.0.1:8765/mcp" spellcheck="false" autocomplete="off">
          <div class="row">
            <label for="local-port">Local server port</label>
            <input id="local-port" type="number" min="1" max="65535" value="8765">
            <button id="start-server" type="button" class="secondary">Start local HTTP server</button>
            <button id="stop-server" type="button" class="secondary" hidden>Stop local server</button>
          </div>
          <p id="server-state" class="hint" aria-live="polite"></p>
        </div>

        <div class="row">
          <button id="connect" type="button">Connect</button>
          <button id="disconnect" type="button" class="secondary" disabled>Disconnect</button>
        </div>
        <p id="conn-message" class="message" aria-live="polite"></p>
      </section>

      <!-- 2. Tools: what tools/list returned, and a tools/call form. -->
      <section class="panel" aria-labelledby="tools-h">
        <h2 id="tools-h">2. Call a tool</h2>
        <label for="tool-select">Tool (from <code>tools/list</code>)</label>
        <select id="tool-select" disabled><option>Connect first</option></select>
        <p id="tool-description" class="description"></p>
        <details id="schema-details">
          <summary>inputSchema</summary>
          <pre id="tool-schema" class="json"></pre>
        </details>
        <label for="args">Arguments (JSON, pre-filled from <code>inputSchema</code>)</label>
        <textarea id="args" rows="5" spellcheck="false" disabled>{}</textarea>
        <div class="row">
          <button id="run" type="button" disabled>Run <kbd>Ctrl</kbd>+<kbd>Enter</kbd></button>
        </div>
        <div id="result-box" class="result" hidden>
          <h3>Result <span id="result-flag" class="badge"></span></h3>
          <p id="result-text" class="result-text"></p>
          <details>
            <summary>Raw <code>CallToolResult</code></summary>
            <pre id="result-json" class="json"></pre>
          </details>
        </div>
      </section>
    </section>

    <!-- 3. Live trace of every JSON-RPC message. -->
    <section class="column panel trace-panel" aria-labelledby="trace-h">
      <div class="trace-head">
        <h2 id="trace-h">3. Protocol trace</h2>
        <div class="row">
          <label class="inline"><input id="autoscroll" type="checkbox" checked> Auto-scroll</label>
          <button id="expand-all" type="button" class="secondary">Expand all</button>
          <button id="clear" type="button" class="secondary">Clear</button>
          <a id="export" class="button secondary" href="/api/trace/export" download="mcp-trace.jsonl">Export trace</a>
        </div>
      </div>
      <p class="legend">
        <span class="dir out">→</span> client to server
        <span class="dir in">←</span> server to client.
        A <b>request</b> has an id and expects a <b>response</b> with the same id;
        a <b>notification</b> has no id. Click an entry for raw JSON.
      </p>
      <ol id="trace-list" class="trace-list" tabindex="-1" aria-live="off"></ol>
      <p id="trace-empty" class="hint">No messages yet. Connect to see <code>server/discover</code>.</p>
    </section>
  </main>

  <!-- Scenario: synthetic J2-J6 directorate agents talking to each other over MCP. -->
  <main id="panel-scenario" class="scenario" role="tabpanel" aria-labelledby="tab-scenario" hidden>
    <div class="marking" role="note">SYNTHETIC // UNCLASSIFIED // EXERCISE ONLY</div>

    <section class="panel" aria-labelledby="scn-h">
      <h2 id="scn-h">Directorate agents talking over MCP</h2>
      <p class="hint">
        J2 intelligence, J3 operations and fires, J4 contested logistics, J5 plans and J6 C4 and cyber each run
        as their own MCP server on Streamable HTTP and call each other as MCP clients. The agents' own reasoning is
        plain Python, and the theater, units and mission names are fictional. This page is the operator console (HOST):
        it applies the approval policy and stops for you at the irreversible step.
      </p>
      <fieldset class="driver">
        <legend>Who chooses the calls</legend>
        <label><input type="radio" name="scn-driver" value="scripted" checked> Scripted storyline</label>
        <label><input type="radio" name="scn-driver" value="model"> A model, through the same approval gate</label>
        <p id="scn-model" class="hint"></p>
      </fieldset>
      <fieldset class="driver">
        <legend>Zero trust (slice 4a)</legend>
        <label><input type="checkbox" id="scn-gateway" checked> Signed identities and a policy gateway (port 8800)</label>
        <label><input type="checkbox" id="scn-probe"> Afterwards, probe the gateway with calls it must refuse</label>
      </fieldset>
      <div class="row">
        <button id="scn-start" type="button">Start scenario</button>
        <button id="scn-stop" type="button" class="secondary" disabled>Stop agents</button>
        <span id="scn-status" class="status" role="status" aria-live="polite">Idle</span>
      </div>
      <p id="scn-message" class="message" aria-live="polite"></p>
    </section>

    <section id="scn-decision" class="panel decision" aria-labelledby="scn-decision-h" hidden>
      <h2 id="scn-decision-h" tabindex="-1">Human in the loop: your decision is required</h2>
      <div id="scn-nomination"></div>
      <p id="scn-signing" class="hint"></p>
      <label for="scn-approver">Your name or role (recorded with the decision)</label>
      <input id="scn-approver" type="text" autocomplete="off" spellcheck="false">
      <div class="row">
        <button id="scn-approve" type="button">Approve</button>
        <button id="scn-reject" type="button">Reject</button>
        <button id="scn-skip" type="button" class="secondary">Leave pending</button>
      </div>
      <p class="hint">Only the decision and your name are recorded; no effects are simulated. Leave pending: nothing happens.</p>
      <p id="scn-decision-message" class="message" aria-live="polite"></p>
    </section>

    <section id="scn-integrity" class="panel" aria-labelledby="integrity-h" hidden>
      <h2 id="integrity-h">Integrity checks (slice 4b)</h2>
      <p id="scn-approval"></p>
      <h3>Trace hash chains, per participant</h3>
      <ul id="scn-verify" class="verify"></ul>
      <p class="hint">Check them again at any time with <code>python -m workbench.trace verify &lt;run directory&gt;</code>.</p>
    </section>

    <div class="scenario-grid">
      <section class="panel" aria-labelledby="lanes-h">
        <h2 id="lanes-h">Agent-to-agent hops</h2>
        <p class="legend">
          One row per <code>tools/call</code>, oldest first: the arrow runs from the caller's lane to the agent it called.
          Rows from HOST show the host's approval policy: <span class="badge mode-on">human on the loop</span>
          <span class="badge mode-in">human in the loop</span>; unmarked HOST calls run automatically (read-only).
        </p>
        <div id="lanes" class="lanes">
          <div class="lane-head" aria-hidden="true"></div>
        </div>
        <p id="lanes-empty" class="hint">No hops yet. Start the scenario.</p>
      </section>
      <section class="panel" aria-labelledby="story-h">
        <h2 id="story-h">Narrative</h2>
        <ol id="scn-events" class="events"></ol>
        <p id="scn-run" class="hint"></p>
      </section>
    </div>

    <div class="marking" role="note">SYNTHETIC // UNCLASSIFIED // EXERCISE ONLY</div>
  </main>

  <script src="/static/app.js"></script>
</body>
</html>
```

### `workbench/ui/static/style.css`

```css
/* MCP Workbench: system fonts only, no external assets. */
:root {
  --bg: #f6f7f9;
  --panel: #ffffff;
  --text: #1d2330;
  --muted: #5b6475;
  --border: #d8dce4;
  --accent: #1f5fbf;
  --accent-text: #ffffff;
  --out: #1f5fbf;      /* client -> server */
  --in: #1b7f4b;       /* server -> client */
  --err: #b3261e;
  --code-bg: #f1f3f6;
  --focus: #ffb000;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  font-size: 15px;
  color: var(--text);
  background: var(--bg);
}
* { box-sizing: border-box; }
/* Component display rules must never defeat the hidden attribute. */
[hidden] { display: none !important; }
body { margin: 0; }
code, pre, kbd, textarea, input[type="url"] { font-family: ui-monospace, "Cascadia Mono", Consolas, "Liberation Mono", monospace; }
code { background: var(--code-bg); padding: 0 .25em; border-radius: 3px; }
kbd { font-size: .75em; border: 1px solid currentColor; border-radius: 3px; padding: 0 .3em; opacity: .85; }

.skip { position: absolute; left: -999px; }
.skip:focus { left: 1rem; top: .5rem; background: var(--panel); padding: .4rem; z-index: 10; }
:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }

.topbar { display: flex; flex-wrap: wrap; align-items: baseline; gap: .5rem 1.25rem; padding: .8rem 1.25rem; background: var(--panel); border-bottom: 1px solid var(--border); }
.topbar h1 { font-size: 1.3rem; margin: 0; }
.tagline { margin: 0; color: var(--muted); }
.status { margin-left: auto; padding: .25rem .7rem; border-radius: 999px; background: var(--code-bg); color: var(--muted); font-size: .9rem; }
.status.ok { background: #e3f4ea; color: var(--in); }
.status.bad { background: #fbe6e4; color: var(--err); }

.layout { display: grid; grid-template-columns: minmax(320px, 440px) 1fr; gap: 1rem; padding: 1rem; align-items: start; }
@media (max-width: 900px) { .layout { grid-template-columns: 1fr; } }
.column { display: flex; flex-direction: column; gap: 1rem; min-width: 0; }
.panel { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; }
.panel h2 { font-size: 1.05rem; margin: 0 0 .75rem; }
.panel h3 { font-size: .95rem; margin: .25rem 0; }

label { display: block; font-weight: 600; margin: .6rem 0 .25rem; }
label.inline, .transport label { font-weight: normal; display: flex; align-items: baseline; gap: .4rem; margin: .3rem 0; }
.hint { color: var(--muted); font-size: .85rem; font-weight: normal; }
fieldset { border: 1px solid var(--border); border-radius: 6px; margin: 0; padding: .4rem .8rem .6rem; }
legend { font-weight: 600; padding: 0 .3rem; }
input[type="url"], input[type="number"], select, textarea { width: 100%; padding: .45rem .5rem; border: 1px solid var(--border); border-radius: 5px; font-size: .92rem; background: #fff; color: var(--text); }
input[type="number"] { width: 6.5rem; }
textarea { resize: vertical; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; margin-top: .6rem; }
.row label { margin: 0; }

button, .button { font: inherit; padding: .45rem .9rem; border-radius: 5px; border: 1px solid var(--accent); background: var(--accent); color: var(--accent-text); cursor: pointer; text-decoration: none; display: inline-block; font-size: .92rem; }
button.secondary, .button.secondary { background: #fff; color: var(--accent); }
button:disabled { opacity: .5; cursor: not-allowed; }

.message { min-height: 1.2em; margin: .5rem 0 0; font-size: .9rem; }
.message.error { color: var(--err); }
.description { color: var(--muted); font-size: .9rem; margin: .4rem 0; }
.result { margin-top: .8rem; border-top: 1px solid var(--border); padding-top: .5rem; }
.result-text { white-space: pre-wrap; margin: .3rem 0; }
.json { background: var(--code-bg); padding: .6rem; border-radius: 5px; overflow-x: auto; font-size: .82rem; margin: .4rem 0; white-space: pre; }

.badge { display: inline-block; font-size: .75rem; padding: .05rem .45rem; border-radius: 999px; background: var(--code-bg); color: var(--muted); font-weight: 600; vertical-align: middle; }
.badge.ok { background: #e3f4ea; color: var(--in); }
.badge.error { background: #fbe6e4; color: var(--err); }
.badge.hdr { background: #e8eefb; color: var(--out); font-family: ui-monospace, Consolas, monospace; font-weight: normal; }

.trace-panel { position: sticky; top: 1rem; max-height: calc(100vh - 6rem); display: flex; flex-direction: column; }
.trace-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: .5rem; }
.trace-head h2 { margin: 0; }
.trace-head .row { margin: 0; }
.legend { color: var(--muted); font-size: .85rem; margin: .6rem 0; }
.dir { font-weight: 700; }
.dir.out { color: var(--out); }
.dir.in { color: var(--in); }
.trace-list { list-style: none; margin: 0; padding: 0; overflow-y: auto; flex: 1; border-top: 1px solid var(--border); }
.trace-list li { border-bottom: 1px solid var(--border); }
.trace-list summary { cursor: pointer; padding: .4rem .3rem; display: flex; flex-wrap: wrap; gap: .25rem .55rem; align-items: center; font-size: .88rem; }
.trace-list summary:hover { background: var(--code-bg); }
.trace-list .seq { color: var(--muted); font-variant-numeric: tabular-nums; min-width: 2.2em; }
.trace-list .time { color: var(--muted); font-size: .78rem; font-variant-numeric: tabular-nums; }
.trace-list .method { font-family: ui-monospace, Consolas, monospace; font-weight: 600; }
.trace-list .kind { font-size: .78rem; text-transform: uppercase; letter-spacing: .03em; color: var(--muted); }
.trace-list li.error .kind, .trace-list li.transport-error .kind { color: var(--err); }
.trace-body { padding: 0 .4rem .6rem 2.6rem; }
.trace-body h4 { margin: .4rem 0 .2rem; font-size: .8rem; color: var(--muted); text-transform: uppercase; letter-spacing: .03em; }
.headers { font-family: ui-monospace, Consolas, monospace; font-size: .8rem; background: var(--code-bg); padding: .5rem; border-radius: 5px; margin: 0; overflow-x: auto; }
.headers .mcp { color: var(--out); font-weight: 700; }

/* ---------- tabs ---------- */
.tabs { display: flex; gap: .25rem; }
.tabs [role="tab"] { background: #fff; color: var(--accent); padding: .3rem .8rem; }
.tabs [role="tab"][aria-selected="true"] { background: var(--accent); color: var(--accent-text); }

/* ---------- scenario ---------- */
.scenario { padding: 1rem; display: flex; flex-direction: column; gap: 1rem; }
/* Marking banner: green is the conventional colour for UNCLASSIFIED. */
.marking { background: #007a33; color: #fff; text-align: center; font-weight: 700; letter-spacing: .04em; padding: .3rem; border-radius: 4px; font-size: .9rem; }
.scenario-grid { display: grid; grid-template-columns: minmax(0, 3fr) minmax(280px, 2fr); gap: 1rem; align-items: start; }
@media (max-width: 1100px) { .scenario-grid { grid-template-columns: 1fr; } }
.status.wait { background: #fff4d6; color: #7a5200; }

.decision { border: 2px solid #b26a00; }
.decision h2 { color: #7a5200; }
.decision h3 { margin: .8rem 0 .3rem; }
.decision ul { margin: .2rem 0; padding-left: 1.2rem; }
.decision table { border-collapse: collapse; font-size: .88rem; margin: .3rem 0; }
.decision th, .decision td { border: 1px solid var(--border); padding: .2rem .5rem; text-align: left; }
.decision td.num { text-align: right; font-variant-numeric: tabular-nums; }
.decision input[type="text"] { width: min(100%, 24rem); padding: .45rem .5rem; border: 1px solid var(--border); border-radius: 5px; font: inherit; }
.assessment { font-size: 1.05rem; font-weight: 600; }

/* Swimlanes: column 1 is the hop number, then one lane per participant. */
.lanes { --lanes: 6; display: flex; flex-direction: column; font-size: .85rem; }
.lane-head, .hop { display: grid; grid-template-columns: 2.4rem repeat(var(--lanes), minmax(0, 1fr)); align-items: center; }
.lane-head { position: sticky; top: 0; background: var(--panel); border-bottom: 2px solid var(--border); font-weight: 700; z-index: 1; }
.lane-head span { text-align: center; padding: .3rem 0; }
.hop { min-height: 2rem; border-bottom: 1px solid #eef0f4; }
.hop .num { grid-row: 1; grid-column: 1; color: var(--muted); font-variant-numeric: tabular-nums; }
.hop .lane { grid-row: 1; height: 100%; border-left: 1px dashed #dde1e8; }
.hop .bar { grid-row: 1; margin: .2rem .3rem; padding: .15rem .4rem; border-radius: 4px; background: #e8eefb; border: 1px solid #b9c8ec; display: flex; align-items: center; gap: .35rem; min-width: 0; z-index: 0; }
.hop .bar .label { font-family: ui-monospace, Consolas, monospace; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; flex: 1; }
.hop .bar .arrow { font-weight: 700; }
.hop .bar .arrow { order: 2; margin-left: auto; }
.hop .bar.rev .arrow { margin-left: 0; order: -1; }
.hop.from-HOST .bar { background: #eef0f4; border-color: #c9ced8; }
.hop.from-J2 .bar { background: #e8eefb; border-color: #b9c8ec; }
.hop.from-J3 .bar { background: #fbeee4; border-color: #ecc8ad; }
.hop.from-J4 .bar { background: #eaf6ee; border-color: #b6dcc3; }
.hop.from-J5 .bar { background: #f3ecfa; border-color: #d4c1ea; }
.hop.error .bar { background: #fbe6e4; border-color: var(--err); }
.hop.fresh .bar { outline: 2px solid var(--focus); }
.badge.mode-on { background: #fff4d6; color: #7a5200; }
.badge.mode-in { background: #fbe6e4; color: var(--err); }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

.events { list-style: none; margin: 0; padding-left: 0; font-size: .88rem; max-height: 32rem; overflow-y: auto; }
.events li { margin: .15rem 0; white-space: pre-wrap; }
.events li { padding-left: 1.2rem; }
.events li.step { font-weight: 700; margin-top: .5rem; padding-left: 0; }

/* Scenario: driver choice */
fieldset.driver { border: 1px solid var(--border); border-radius: 6px; padding: .4rem .8rem; margin: .6rem 0; }
fieldset.driver label { display: inline-flex; gap: .35rem; align-items: center; margin-right: 1.2rem; font-weight: normal; }
fieldset.driver .hint { margin: .3rem 0 0; }
.hop.refused .bar { outline: 2px dashed var(--err); outline-offset: -2px; }

/* Slice 4b: integrity checks */
.verify { list-style: none; padding: 0; margin: 0.25rem 0; }
.verify li { padding: 0.2rem 0; }
.verify .who { display: inline-block; min-width: 5.5rem; font-family: ui-monospace, Consolas, monospace; font-weight: 600; }
```

### `workbench/ui/static/app.js`

```javascript
// MCP Workbench UI. Plain JavaScript, no build step, no dependencies.
//
// The browser never speaks MCP itself. It calls the workbench's small JSON
// API, and the Python host makes the real MCP calls. The trace pane polls
// /api/trace to show every JSON-RPC message the Python client sent or got.
"use strict";

const $ = (id) => document.getElementById(id);
const state = { tools: [], lastSeq: 0, connected: false };

// ---------- small helpers ----------
async function api(path, body) {
  const options = body === undefined
    ? {}
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text; // textContent: never inject HTML
  return node;
}

function pretty(value) {
  return JSON.stringify(value, null, 2);
}

function selectedTransport() {
  return document.querySelector('input[name="transport"]:checked').value;
}

function setMessage(text, isError = false) {
  const box = $("conn-message");
  box.textContent = text;
  box.className = "message" + (isError ? " error" : "");
}

// ---------- status ----------
function renderStatus(s) {
  state.connected = s.connected;
  const status = $("status");
  if (s.connected) {
    const who = s.server_info ? `${s.server_info.name} ${s.server_info.version || ""}`.trim() : "server";
    status.textContent = `Connected via ${s.transport} to ${who} | protocol ${s.protocol_version}`;
    status.className = "status ok";
  } else {
    status.textContent = s.error ? "Connection failed" : "Not connected";
    status.className = "status" + (s.error ? " bad" : "");
  }
  $("connect").disabled = false;
  $("disconnect").disabled = !s.connected;
  const local = s.local_server || {};
  $("start-server").hidden = !!local.running;
  $("stop-server").hidden = !local.running;
  $("server-state").textContent = local.running
    ? `Local server running at ${local.url} (started by this UI).`
    : "Optional: start this workbench's server over HTTP on this machine.";
  if (!s.connected) setTools([]);
}

async function refreshStatus() {
  try { renderStatus(await api("/api/status")); } catch (e) { /* UI server stopped */ }
}

// ---------- connect / disconnect ----------
$("connect").addEventListener("click", async () => {
  const transport = selectedTransport();
  $("connect").disabled = true;
  setMessage(transport === "stdio" ? "Launching server subprocess..." : "Connecting...");
  try {
    const data = await api("/api/connect", { transport, url: $("url").value });
    renderStatus(data);
    setTools(data.tools || []);
    setMessage(`Negotiated protocol version ${data.protocol_version}. Found ${data.tools.length} tool(s).`);
  } catch (e) {
    setMessage(e.message, true);
    await refreshStatus();
  }
});

$("disconnect").addEventListener("click", async () => {
  renderStatus(await api("/api/disconnect", {}));
  setMessage("Disconnected.");
});

document.querySelectorAll('input[name="transport"]').forEach((radio) =>
  radio.addEventListener("change", () => { $("http-options").hidden = selectedTransport() !== "http"; })
);

$("start-server").addEventListener("click", async () => {
  const port = Number($("local-port").value);
  $("start-server").disabled = true;
  $("server-state").textContent = "Starting...";
  try {
    const data = await api("/api/server/start", { port });
    $("url").value = data.url;
    renderStatus(data);
  } catch (e) {
    $("server-state").textContent = e.message;
  } finally {
    $("start-server").disabled = false;
  }
});

$("stop-server").addEventListener("click", async () => {
  renderStatus(await api("/api/server/stop", {}));
});

// ---------- tools ----------
// Build a starting argument object from a tool's JSON Schema.
function exampleFor(schema) {
  if (!schema || typeof schema !== "object") return null;
  if ("default" in schema) return schema.default;
  if (Array.isArray(schema.examples) && schema.examples.length) return schema.examples[0];
  switch (schema.type) {
    case "string": return "";
    case "integer": case "number": return 0;
    case "boolean": return false;
    case "array": return [];
    case "object": {
      const out = {};
      for (const [key, sub] of Object.entries(schema.properties || {})) out[key] = exampleFor(sub);
      return out;
    }
    default: return null;
  }
}

function setTools(tools) {
  state.tools = tools;
  const select = $("tool-select");
  select.replaceChildren();
  if (!tools.length) {
    select.append(el("option", "", "Connect first"));
  }
  for (const tool of tools) {
    const option = el("option", "", tool.title ? `${tool.name} (${tool.title})` : tool.name);
    option.value = tool.name;
    select.append(option);
  }
  const enabled = tools.length > 0;
  select.disabled = !enabled;
  $("args").disabled = !enabled;
  $("run").disabled = !enabled;
  showTool();
}

function currentTool() {
  return state.tools.find((t) => t.name === $("tool-select").value);
}

function showTool() {
  const tool = currentTool();
  $("tool-description").textContent = tool ? tool.description || "" : "";
  $("tool-schema").textContent = tool ? pretty(tool.inputSchema) : "";
  $("args").value = tool ? pretty(exampleFor(tool.inputSchema) || {}) : "{}";
}

$("tool-select").addEventListener("change", showTool);

async function runTool() {
  const tool = currentTool();
  if (!tool) return;
  let args;
  try {
    args = JSON.parse($("args").value || "{}");
  } catch (e) {
    showResult({ error: `Arguments are not valid JSON: ${e.message}` });
    return;
  }
  $("run").disabled = true;
  try {
    const data = await api("/api/call", { name: tool.name, arguments: args });
    showResult(data);
  } catch (e) {
    showResult({ error: e.message });
  } finally {
    $("run").disabled = false;
  }
}

function showResult(data) {
  $("result-box").hidden = false;
  const flag = $("result-flag");
  if (data.error) {
    flag.textContent = "request failed";
    flag.className = "badge error";
    $("result-text").textContent = data.error;
    $("result-json").textContent = "";
    return;
  }
  const result = data.result;
  flag.textContent = result.isError ? "isError: true" : "isError: false";
  flag.className = "badge " + (result.isError ? "error" : "ok");
  // content[] is what a model reads; prefer the structured definition if present.
  const sc = result.structuredContent;
  if (sc && sc.definition) {
    $("result-text").textContent = `${sc.term} (${sc.category})\n\n${sc.definition}\n\nSee also: ${(sc.see_also || []).join(", ")}\n${sc.spec_reference}`;
  } else {
    $("result-text").textContent = (result.content || []).filter((c) => c.type === "text").map((c) => c.text).join("\n");
  }
  $("result-json").textContent = pretty(result);
}

$("run").addEventListener("click", runTool);
$("args").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    runTool();
  }
});

// ---------- trace ----------
function traceEntry(record) {
  const li = el("li", record.kind);
  const details = el("details");
  const summary = el("summary");
  const outgoing = record.direction === "client->server";

  summary.append(el("span", "seq", `#${record.seq}`));
  summary.append(el("span", "time", record.ts.slice(11, 23)));
  const arrow = el("span", "dir " + (outgoing ? "out" : "in"), outgoing ? "→" : "←");
  arrow.title = outgoing ? "client to server" : "server to client";
  summary.append(arrow);
  summary.append(el("span", "badge", record.transport));
  summary.append(el("span", "kind", record.kind));
  if (record.method) summary.append(el("span", "method", record.method));
  if (record.id !== null && record.id !== undefined) summary.append(el("span", "badge", `id ${record.id}`));

  const http = record.http;
  if (http) {
    if (http.status) {
      summary.append(el("span", "badge " + (http.status < 400 ? "ok" : "error"), `HTTP ${http.status}`));
    }
    if (outgoing) {
      const h = http.mcp_headers || {};
      if (h["Mcp-Method"]) summary.append(el("span", "badge hdr", `Mcp-Method: ${h["Mcp-Method"]}`));
      if (h["Mcp-Name"]) summary.append(el("span", "badge hdr", `Mcp-Name: ${h["Mcp-Name"]}`));
    }
  }
  if (record.payload && record.payload.result && record.payload.result.isError) {
    summary.append(el("span", "badge error", "isError"));
  }
  details.append(summary);

  // Expanded body: notes, HTTP headers, and the raw JSON-RPC payload.
  const body = el("div", "trace-body");
  if (record.note) body.append(el("p", "hint", record.note));
  if (record.protocol_version) body.append(el("p", "hint", `Protocol version: ${record.protocol_version}`));
  if (http) {
    body.append(el("h4", "", `HTTP ${http.method} ${http.url}`));
    body.append(headerBlock("Request headers", http.request_headers));
    if (http.response_headers) body.append(headerBlock(`Response headers (status ${http.status})`, http.response_headers));
  }
  if (record.payload) {
    body.append(el("h4", "", "JSON-RPC message"));
    body.append(el("pre", "json", pretty(record.payload)));
  }
  details.append(body);
  li.append(details);
  return li;
}

function headerBlock(title, headers) {
  const wrap = el("div");
  wrap.append(el("h4", "", title));
  const pre = el("pre", "headers");
  for (const [name, value] of Object.entries(headers || {})) {
    const line = el("div", /^mcp-/i.test(name) ? "mcp" : "", `${name}: ${value}`);
    pre.append(line);
  }
  wrap.append(pre);
  return wrap;
}

async function pollTrace() {
  try {
    const data = await api(`/api/trace?since=${state.lastSeq}`);
    if (data.records.length) {
      const list = $("trace-list");
      const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
      for (const record of data.records) list.append(traceEntry(record));
      state.lastSeq = data.records[data.records.length - 1].seq;
      $("trace-empty").hidden = true;
      if ($("autoscroll").checked && nearBottom) list.scrollTop = list.scrollHeight;
    }
  } catch (e) { /* UI server restarting: try again next tick */ }
  setTimeout(pollTrace, 400);
}

$("clear").addEventListener("click", async () => {
  const data = await api("/api/trace/clear", {});
  state.lastSeq = data.last_seq;
  $("trace-list").replaceChildren();
  $("trace-empty").hidden = false;
});

$("expand-all").addEventListener("click", () => {
  const items = [...document.querySelectorAll("#trace-list details")];
  const open = !items.every((d) => d.open);
  items.forEach((d) => { d.open = open; });
  $("expand-all").textContent = open ? "Collapse all" : "Expand all";
});

// ---------- tabs ----------
const tabs = [$("tab-workbench"), $("tab-scenario")];

function selectTab(tab) {
  for (const t of tabs) {
    const selected = t === tab;
    t.setAttribute("aria-selected", String(selected));
    t.tabIndex = selected ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = !selected;
  }
  tab.focus();
  if (tab.id === "tab-scenario") pollScenario();
}

for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const next = tabs[(tabs.indexOf(tab) + (event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    selectTab(next);
  });
}

// ---------- scenario ----------
// The Python host runs the storyline; this page polls /api/scenario and shows
// the narrative, the agent-to-agent hops and, at the end, the decision panel.
const LANES = ["HOST", "J2", "J3", "J4", "J5", "J6"];
const scn = { lastEvent: 0, hopCount: 0, status: "idle", pendingId: null, timer: null };
const ACTIVE = new Set(["starting", "running", "awaiting_decision"]);
const STATUS_TEXT = {
  idle: "Idle", starting: "Starting agents...", running: "Running",
  awaiting_decision: "Waiting for your decision", finished: "Finished", failed: "Failed", stopped: "Stopped",
};

function setScnMessage(text, isError = false) {
  $("scn-message").textContent = text;
  $("scn-message").className = "message" + (isError ? " error" : "");
}

function buildLaneHead(roles) {
  const head = document.querySelector("#lanes .lane-head");
  if (head.childElementCount) return;
  head.append(el("span", "", "#"));
  for (const lane of LANES) {
    const cell = el("span", "", lane);
    cell.title = roles[lane] || lane;
    head.append(cell);
  }
}

function hopRow(hop, n, fresh) {
  const from = LANES.indexOf(hop.from);
  const to = LANES.indexOf(hop.to);
  const row = el("div", `hop from-${hop.from}` + (hop.is_error ? " error" : "") + (hop.refused ? " refused" : "") + (fresh ? " fresh" : ""));
  row.setAttribute("role", "listitem");
  row.append(el("span", "num", String(n)));
  LANES.forEach((_, i) => {
    const lane = el("span", "lane");
    lane.style.gridColumn = String(i + 2);
    lane.setAttribute("aria-hidden", "true");
    row.append(lane);
  });
  const args = Object.entries(hop.arguments || {})
    .filter(([k]) => k !== "reason" && k !== "rationale")
    .map(([k, v]) => `${k}=${v}`).join(", ");
  const bar = el("span", "bar" + (to < from ? " rev" : ""));
  bar.style.gridColumn = `${Math.min(from, to) + 2} / ${Math.max(from, to) + 3}`;
  bar.append(el("span", "sr-only", `Hop ${n}: ${hop.from} calls ${hop.to}: `));
  bar.append(el("span", "arrow", to < from ? "←" : "→"));
  bar.append(el("span", "label", `${hop.tool}(${args})`));
  if (hop.mode === "human_on_loop") bar.append(el("span", "badge mode-on", "human on the loop"));
  if (hop.mode === "human_in_loop") bar.append(el("span", "badge mode-in", "human in the loop"));
  if (hop.refused) {
    bar.append(el("span", "badge error", "refused"));
    bar.append(el("span", "sr-only", ` by the gateway: ${hop.reason}`));
  }
  else if (hop.is_error) bar.append(el("span", "badge error", "tool error"));
  bar.title = hop.refused ? `${hop.from} → ${hop.to}  ${hop.tool}: refused (${hop.reason})`
    : `${hop.from} → ${hop.to}  ${hop.tool}(${args})  Mcp-Name: ${hop.mcp_name_header || "-"}`;
  row.append(bar);
  return row;
}

function renderHops(hops) {
  if (hops.length === scn.hopCount) return;
  const lanes = $("lanes");
  lanes.setAttribute("role", "list");
  lanes.querySelectorAll(".hop").forEach((r) => r.remove());
  hops.forEach((hop, i) => lanes.append(hopRow(hop, i + 1, i >= scn.hopCount && scn.hopCount > 0)));
  scn.hopCount = hops.length;
  $("lanes-empty").hidden = hops.length > 0;
}

function renderEvents(events) {
  // A poll that was already in flight can return events we have shown; skip them.
  const fresh = events.filter((e) => e.seq > scn.lastEvent);
  const list = $("scn-events");
  for (const event of fresh) {
    list.append(el("li", /^\d+\. /.test(event.text) ? "step" : "", event.text.trim()));
  }
  if (fresh.length) {
    scn.lastEvent = fresh[fresh.length - 1].seq;
    list.scrollTop = list.scrollHeight;
  }
}

function listBlock(title, items) {
  const wrap = el("div");
  wrap.append(el("h3", "", title));
  const ul = el("ul");
  for (const item of items) ul.append(el("li", "", item));
  wrap.append(ul);
  return wrap;
}

function renderNomination(nom) {
  const ev = nom.evidence;
  const box = $("scn-nomination");
  box.replaceChildren();
  box.append(el("p", "", `Nomination ${nom.id} at ${nom.nai}. ${nom.rationale}`));
  box.append(el("p", "assessment", `J2 assessment: ${ev.likelihood} (p=${ev.probability}), ${ev.confidence} confidence`));
  box.append(listBlock("Why this confidence", ev.drivers));
  box.append(listBlock("What would change it", ev.would_change));
  box.append(el("h3", "", "Evidence counted"));
  const table = el("table");
  const head = el("tr");
  for (const h of ["Report", "Discipline", "Rating", "Age (h)", "Weight"]) head.append(el("th", "", h));
  table.append(head);
  for (const r of ev.reports) {
    const tr = el("tr");
    tr.append(el("td", "", r.id), el("td", "", r.discipline), el("td", "", r.rating),
      el("td", "num", String(r.age_hours)), el("td", "num", String(r.weight)));
    table.append(tr);
  }
  box.append(table);
  if (ev.set_aside.length) box.append(listBlock("Set aside", ev.set_aside.map((s) => `${s.report_id}: ${s.reason}`)));
}

function renderScenario(data) {
  buildLaneHead(data.roles || {});
  scn.status = data.status;
  const pill = $("scn-status");
  pill.textContent = STATUS_TEXT[data.status] || data.status;
  pill.className = "status" + (data.status === "finished" ? " ok" : data.status === "failed" ? " bad"
    : data.status === "awaiting_decision" ? " wait" : "");
  $("scn-start").disabled = ACTIVE.has(data.status);
  $("scn-stop").disabled = !data.agents_running && !ACTIVE.has(data.status);
  if (data.error) setScnMessage(data.error, true);
  renderEvents(data.events || []);
  renderHops(data.hops || []);

  const waiting = data.status === "awaiting_decision" && data.pending;
  $("scn-decision").hidden = !waiting;
  $("tab-alert").hidden = !waiting;
  if (waiting && scn.pendingId !== data.pending.id) {
    scn.pendingId = data.pending.id;
    renderNomination(data.pending);
    $("scn-decision-message").textContent = "";
    document.title = "Decision required - MCP Workbench";
    $("scn-decision-h").focus();
  }
  if (!waiting) {
    scn.pendingId = null;
    document.title = "MCP Workbench";
  }
  $("scn-signing").textContent = data.approval_key
    ? `Your decision is signed with the operator console's Ed25519 key ${data.approval_key}, together with a hash ` +
      "of the evidence shown here. J3 checks the signature and refuses anything that does not match."
    : "";
  renderIntegrity(data);
  renderModel(data.model);
  const run = [];
  if (data.correlation_id) run.push(`Correlation ID ${data.correlation_id}`);
  if (data.run_dir) run.push(`traces in ${data.run_dir}`);
  if (data.agents_running && data.urls && data.urls.J2) run.push(`agents up (J2 at ${data.urls.J2})`);
  $("scn-run").textContent = run.join("; ");
}

// Slice 4b: the signed approval J3 verified, and each participant's hash-chain check.
function renderIntegrity(data) {
  const summary = data.summary || {};
  const checks = summary.trace_verification;
  const approval = summary.decision && summary.decision.approval;
  $("scn-integrity").hidden = !checks && !approval;
  if ($("scn-integrity").hidden) return;
  $("scn-approval").textContent = approval
    ? `Decision ${summary.decision.status} by ${summary.decision.decided_by}: signed (${approval.algorithm}, key ` +
      `${approval.key_fingerprint}) and verified by ${approval.verified_by}. Evidence hash ` +
      `${approval.evidence_sha256.slice(0, 16)}…`
    : summary.decision === null ? "No decision was made, so nothing was signed." : "";
  const list = $("scn-verify");
  list.replaceChildren();
  const names = Object.keys(data.roles || {}).filter((r) => r !== "HOST");
  const order = ["HOST", ...names, "GATEWAY", "PROBE", "MODEL"];
  for (const who of order) {
    const result = checks && checks[who];
    if (!result && !names.includes(who)) continue;
    const li = el("li");
    li.append(el("span", "who", who));
    if (!result) {
      li.append(el("span", "badge", "no trace"), el("span", "", " made no outgoing calls, so there is nothing to check"));
    } else {
      li.append(el("span", "badge " + (result.ok ? "ok" : "error"), result.ok ? "trace verified" : "FAILED"),
        el("span", "", " " + result.summary));
    }
    list.append(li);
  }
}

function renderModel(model) {
  const el = $("scn-model");
  if (!model) { el.textContent = ""; return; }
  if (!model.ok) {
    el.textContent = `Model settings (WORKBENCH_LLM_* where the UI runs): ${model.error}`;
    return;
  }
  const parts = [`provider ${model.provider}`, `model ${model.model}`];
  if (model.base_url) parts.push(`endpoint ${model.base_url}`);
  if (model.api_key_env) parts.push(`key from ${model.api_key_env}`);
  if (model.fallbacks) parts.push("refusal fallbacks on");
  el.textContent = `Model settings (WORKBENCH_LLM_* where the UI runs): ${parts.join(", ")}. ` +
    (model.provider === "scripted" ? "The scripted provider replays the storyline through the model loop, offline." : "");
}

async function pollScenario() {
  clearTimeout(scn.timer);
  try {
    renderScenario(await api(`/api/scenario?since=${scn.lastEvent}`));
  } catch (e) { /* UI restarting */ }
  const visible = !$("panel-scenario").hidden;
  scn.timer = setTimeout(pollScenario, ACTIVE.has(scn.status) || visible ? 500 : 3000);
}

$("scn-start").addEventListener("click", async () => {
  $("scn-start").disabled = true;
  setScnMessage("Starting the five agents (a few seconds)...");
  $("scn-events").replaceChildren();
  scn.lastEvent = 0;
  scn.hopCount = 0;
  $("lanes").querySelectorAll(".hop").forEach((r) => r.remove());
  try {
    const driver = document.querySelector('input[name="scn-driver"]:checked').value;
    const gateway = $("scn-gateway").checked;
    const probe = gateway && $("scn-probe").checked;
    renderScenario(await api("/api/scenario/start", { driver, gateway, probe }));
    setScnMessage("");
  } catch (e) {
    setScnMessage(e.message, true);
    $("scn-start").disabled = false;
  }
  pollScenario();
});

$("scn-stop").addEventListener("click", async () => {
  renderScenario(await api("/api/scenario/stop", {}));
  setScnMessage("Agents stopped.");
});

async function decide(decision) {
  const approver = $("scn-approver").value;
  try {
    renderScenario(await api("/api/scenario/decide", { decision, approver }));
    $("scn-start").focus();
  } catch (e) {
    $("scn-decision-message").textContent = e.message;
    $("scn-decision-message").className = "message error";
    if (decision !== "skip") $("scn-approver").focus();
  }
}
$("scn-approve").addEventListener("click", () => decide("approve"));
$("scn-reject").addEventListener("click", () => decide("reject"));
$("scn-skip").addEventListener("click", () => decide("skip"));

refreshStatus();
pollTrace();
setInterval(refreshStatus, 5000);
pollScenario();
```

### `scripts/smoke_inmemory.py`

```python
"""Talk to the server object directly, with no transport at all.

SDK v2's ``Client`` also accepts the server object itself and connects
in-process. The calls still go through the real protocol layer
(server/discover, tools/list, tools/call), just without bytes on a wire.
Useful as a first check that the server works before trying a transport.

    python scripts/smoke_inmemory.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import anyio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp import Client  # noqa: E402

from workbench.server import build_server  # noqa: E402


async def main() -> None:
    async with Client(build_server()) as client:
        print("protocol version:", client.protocol_version)
        tools = await client.list_tools()
        print("tools:", [tool.name for tool in tools.tools])
        good = await client.call_tool("define_mcp_term", {"term": "stdio"})
        print("stdio ->", good.structured_content["category"] if good.structured_content else None)
        bad = await client.call_tool("define_mcp_term", {"term": "tool/cal"})
        print("tool/cal -> isError:", bad.is_error)


if __name__ == "__main__":
    anyio.run(main)
```

### `scripts/build_handoff.py`

```python
"""Build the hand-off package: refresh the Markdown, then render DOCX and PDF.

    python scripts/build_handoff.py            # refresh + render
    python scripts/build_handoff.py --no-pandoc  # force the pure-Python renderers

Steps
1. Section 7 (tests) and Section 8 (appendix) of
   ``docs/handoff/MCP_Workbench_Handoff.md`` are regenerated from the real files
   between ``<!-- BEGIN:... -->`` / ``<!-- END:... -->`` markers, so the document
   can never drift from the code.
2. DOCX: pandoc if installed, otherwise python-docx.
   PDF: pandoc if it has a PDF engine, otherwise fpdf2.
   Code blocks are monospaced in every renderer.

python-docx and fpdf2 are dev-only dependencies (``requirements-dev.lock``).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HANDOFF_DIR = ROOT / "docs" / "handoff"
SOURCE_MD = HANDOFF_DIR / "MCP_Workbench_Handoff.md"
OUT_DOCX = HANDOFF_DIR / "MCP_Workbench_Handoff.docx"
OUT_PDF = HANDOFF_DIR / "MCP_Workbench_Handoff.pdf"

TEST_FILES = [
    "tests/__init__.py",
    "tests/conftest.py",
    "tests/e2e_helpers.py",
    "tests/test_glossary.py",
    "tests/test_e2e_stdio.py",
    "tests/test_e2e_http.py",
    "tests/test_trace.py",
    "tests/test_server_status.py",
    "tests/test_scenario.py",
    "tests/fake_llm.py",
    "tests/test_llm.py",
    "tests/test_gateway.py",
    "tests/test_approval_trace.py",
    "tests/test_ui.py",
]

APPENDIX_FILES = [
    ".gitignore",
    "pyproject.toml",
    "requirements.lock",
    "requirements-dev.lock",
    "requirements-llm.lock",
    "workbench/__init__.py",
    "workbench/__main__.py",
    "workbench/netutil.py",
    "workbench/server/__init__.py",
    "workbench/server/__main__.py",
    "workbench/server/app.py",
    "workbench/server/glossary.py",
    "workbench/server/glossary.json",
    "workbench/server/status.py",
    "workbench/client/__init__.py",
    "workbench/client/__main__.py",
    "workbench/client/connection.py",
    "workbench/trace/__init__.py",
    "workbench/trace/__main__.py",
    "workbench/trace/recorder.py",
    "workbench/trace/chain.py",
    "workbench/trace/transport.py",
    "workbench/scenario/__init__.py",
    "workbench/scenario/world.py",
    "workbench/scenario/fusion.py",
    "workbench/scenario/agents.py",
    "workbench/scenario/policy.py",
    "workbench/scenario/vignette.py",
    "workbench/scenario/hops.py",
    "workbench/scenario/processes.py",
    "workbench/scenario/llm.py",
    "workbench/scenario/driver.py",
    "workbench/scenario/identity.py",
    "workbench/scenario/acl.py",
    "workbench/scenario/gateway.py",
    "workbench/scenario/probes.py",
    "workbench/scenario/approval.py",
    "workbench/scenario/runner.py",
    "workbench/scenario/__main__.py",
    "workbench/ui/__init__.py",
    "workbench/ui/app.py",
    "workbench/ui/static/index.html",
    "workbench/ui/static/style.css",
    "workbench/ui/static/app.js",
    "scripts/smoke_inmemory.py",
    "scripts/build_handoff.py",
    "README.md",
]

LANGS = {".py": "python", ".json": "json", ".toml": "toml", ".html": "html", ".css": "css", ".js": "javascript", ".md": "markdown"}


# ---------------------------------------------------------------------------
# 1. Refresh the generated sections
# ---------------------------------------------------------------------------


def fenced(path: str) -> str:
    """A file as a fenced code block, with a fence longer than any backticks inside it."""
    text = (ROOT / path).read_text(encoding="utf-8").rstrip("\n")
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    lang = LANGS.get(Path(path).suffix, "text")
    if text == "":
        text = "# (empty file)"
    return f"{fence}{lang}\n{text}\n{fence}"


def render_files(paths: list[str]) -> str:
    """One level-3 heading plus a fenced block per file."""
    return "\n\n".join(f"### `{path}`\n\n{fenced(path)}" for path in paths)


def replace_between(text: str, name: str, body: str) -> str:
    begin, end = f"<!-- BEGIN:{name} -->", f"<!-- END:{name} -->"
    start, stop = text.index(begin) + len(begin), text.index(end)
    return text[:start] + "\n\n" + body + "\n\n" + text[stop:]


def refresh_markdown() -> str:
    text = SOURCE_MD.read_text(encoding="utf-8")
    text = replace_between(text, "TESTS", render_files(TEST_FILES))
    appendix = render_files(APPENDIX_FILES) + "\n\nThe test files are listed verbatim in Section 7."
    text = replace_between(text, "APPENDIX", appendix)
    SOURCE_MD.write_text(text, encoding="utf-8", newline="\n")
    return text


# ---------------------------------------------------------------------------
# 2. A small Markdown block parser for the pure-Python renderers
# ---------------------------------------------------------------------------


@dataclass
class Block:
    kind: str  # heading | code | table | bullet | number | para | rule
    text: str = ""
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)


def parse_markdown(text: str) -> list[Block]:
    lines = text.splitlines()
    blocks: list[Block] = []
    i = 0
    para: list[str] = []

    def flush() -> None:
        if para:
            blocks.append(Block("para", " ".join(s.strip() for s in para)))
            para.clear()

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        fence = re.match(r"^(`{3,})", stripped)
        if fence:
            flush()
            marker = fence.group(1)
            body = []
            i += 1
            while i < len(lines) and lines[i].strip() != marker:
                body.append(lines[i])
                i += 1
            blocks.append(Block("code", "\n".join(body)))
        elif stripped.startswith("<!--"):
            flush()
        elif m := re.match(r"^(#{1,6})\s+(.*)", line):
            flush()
            blocks.append(Block("heading", m.group(2).strip(), level=len(m.group(1))))
        elif stripped == "---":
            flush()
            blocks.append(Block("rule"))
        elif stripped.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                row = lines[i].strip()
                if not re.match(r"^\|[\s\-:|]+\|$", row):
                    cells = re.split(r"(?<!\\)\|", row.strip("|"))
                    rows.append([c.strip().replace("\\|", "|") for c in cells])
                i += 1
            blocks.append(Block("table", rows=rows))
            continue
        elif m := re.match(r"^\s*[*-]\s+(.*)", line):
            flush()
            item = [m.group(1)]
            while i + 1 < len(lines) and lines[i + 1].startswith("  ") and lines[i + 1].strip() and not re.match(r"^\s*[*-]\s", lines[i + 1]):
                i += 1
                item.append(lines[i].strip())
            blocks.append(Block("bullet", " ".join(item)))
        elif m := re.match(r"^\s*(\d+)\.\s+(.*)", line):
            flush()
            item = [m.group(2)]
            while i + 1 < len(lines) and lines[i + 1].startswith("   ") and lines[i + 1].strip():
                i += 1
                item.append(lines[i].strip())
            blocks.append(Block("number", " ".join(item), level=int(m.group(1))))
        elif stripped == "":
            flush()
        else:
            para.append(line)
        i += 1
    flush()
    return blocks


INLINE = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*)")


def inline_runs(text: str) -> list[tuple[str, str]]:
    """Split text into (style, text) runs: style is 'code', 'bold' or ''."""
    runs = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("`") and part.endswith("`"):
            runs.append(("code", part[1:-1]))
        elif part.startswith("**") and part.endswith("**"):
            runs.append(("bold", part[2:-2]))
        else:
            # *italic* has no special style here; drop the asterisks.
            runs.append(("", re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?!\*)", r"\1", part).replace("\\|", "|")))
    return runs


# ---------------------------------------------------------------------------
# 3a. DOCX with python-docx
# ---------------------------------------------------------------------------


def build_docx_python(blocks: list[Block], out: Path) -> None:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10.5)

    def add_runs(paragraph, text: str) -> None:
        for style, chunk in inline_runs(text):
            run = paragraph.add_run(chunk)
            if style == "code":
                run.font.name = "Consolas"
                run.font.size = Pt(9.5)
            elif style == "bold":
                run.bold = True

    for block in blocks:
        if block.kind == "heading":
            doc.add_heading(block.text.replace("`", ""), level=min(block.level, 4))
        elif block.kind == "para":
            add_runs(doc.add_paragraph(), block.text)
        elif block.kind == "bullet":
            add_runs(doc.add_paragraph(style="List Bullet"), block.text)
        elif block.kind == "number":
            add_runs(doc.add_paragraph(style="List Number"), block.text)
        elif block.kind == "code":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(6)
            run = p.add_run(block.text)
            run.font.name = "Consolas"
            run.font.size = Pt(8)
        elif block.kind == "table" and block.rows:
            width = max(len(r) for r in block.rows)
            table = doc.add_table(rows=0, cols=width)
            table.style = "Table Grid"
            for r, row in enumerate(block.rows):
                cells = table.add_row().cells
                for c in range(width):
                    para = cells[c].paragraphs[0]
                    add_runs(para, row[c] if c < len(row) else "")
                    for run in para.runs:
                        run.font.size = Pt(8.5)
                        if r == 0:
                            run.bold = True
        elif block.kind == "rule":
            doc.add_paragraph()
    doc.save(str(out))


# ---------------------------------------------------------------------------
# 3b. PDF with fpdf2
# ---------------------------------------------------------------------------

FONT_CANDIDATES = {
    "sans": [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    "sans_bold": [
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "mono": [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ],
}

ASCII_FALLBACK = {"\u2192": "->", "\u2190": "<-", "\u2014": "-", "\u2013": "-", "\u201c": '"', "\u201d": '"', "\u2019": "'", "\u2018": "'", "\u2026": "..."}


def _first_existing(paths: list[str]) -> str | None:
    return next((p for p in paths if Path(p).exists()), None)


def build_pdf_python(blocks: list[Block], out: Path) -> None:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(15, 15, 15)

    sans, sans_bold, mono = (_first_existing(FONT_CANDIDATES[k]) for k in ("sans", "sans_bold", "mono"))
    unicode_ok = bool(sans and mono)
    if unicode_ok:
        pdf.add_font("Body", "", sans)
        pdf.add_font("Body", "B", sans_bold or sans)
        pdf.add_font("Mono", "", mono)
        body, code = "Body", "Mono"
    else:  # core PDF fonts: Latin-1 only
        body, code = "Helvetica", "Courier"

    def clean(text: str) -> str:
        if unicode_ok:
            return text
        for k, v in ASCII_FALLBACK.items():
            text = text.replace(k, v)
        return text.encode("latin-1", "replace").decode("latin-1")

    def plain(text: str) -> str:
        return clean("".join(chunk for _, chunk in inline_runs(text)))

    def markdown_line(text: str, size: float, indent: float = 0) -> None:
        """Write one paragraph run by run: **bold** in bold, `code` in the mono font."""
        old_margin = pdf.l_margin
        pdf.set_left_margin(old_margin + indent)
        pdf.set_x(pdf.l_margin)
        line_height = size * 0.5
        for style, chunk in inline_runs(text):
            if style == "code":
                pdf.set_font(code, "", size * 0.9)
            else:
                pdf.set_font(body, "B" if style == "bold" else "", size)
            pdf.write(line_height, clean(chunk))
        pdf.ln(line_height)
        pdf.set_left_margin(old_margin)

    pdf.add_page()
    for block in blocks:
        if block.kind == "heading":
            size = {1: 18, 2: 14, 3: 12}.get(block.level, 11)
            if block.level <= 2 and pdf.get_y() > 200:
                pdf.add_page()
            pdf.ln(3)
            pdf.set_font(body, "B", size)
            pdf.multi_cell(0, size * 0.55, plain(block.text), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(1)
        elif block.kind == "para":
            markdown_line(block.text, 10)
            pdf.ln(1.5)
        elif block.kind in ("bullet", "number"):
            prefix = "- " if block.kind == "bullet" else f"{block.level}. "
            markdown_line(prefix + block.text, 10, indent=4)
        elif block.kind == "code":
            pdf.set_font(code, "", 7.2)
            pdf.set_fill_color(242, 243, 246)
            pdf.ln(1)
            for raw in block.text.split("\n"):
                pdf.multi_cell(0, 3.3, clean(raw.expandtabs(4)) or " ", fill=True, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(2)
        elif block.kind == "table" and block.rows:
            pdf.set_font(body, "", 8)
            width = max(len(r) for r in block.rows)
            try:
                with pdf.table(text_align="LEFT", line_height=3.6, first_row_as_headings=True) as table:
                    for row in block.rows:
                        cells = table.row()
                        for c in range(width):
                            cells.cell(plain(row[c]) if c < len(row) else "")
            except Exception:  # noqa: BLE001 - very wide tables: fall back to text
                for row in block.rows:
                    markdown_line(" | ".join(row), 8)
            pdf.ln(2)
        elif block.kind == "rule":
            pdf.ln(2)
    pdf.output(str(out))


# ---------------------------------------------------------------------------
# 4. pandoc
# ---------------------------------------------------------------------------

PDF_ENGINES = ["xelatex", "lualatex", "pdflatex", "wkhtmltopdf", "weasyprint", "typst"]


def pandoc(source: Path, out: Path, extra: list[str]) -> bool:
    exe = shutil.which("pandoc")
    if not exe:
        return False
    cmd = [exe, str(source), "--from", "gfm", "-o", str(out), *extra]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"pandoc failed ({result.stderr.strip()[:200]}); falling back", file=sys.stderr)
        return False
    return True


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-pandoc", action="store_true", help="Use python-docx and fpdf2 even if pandoc exists.")
    args = parser.parse_args(argv)

    text = refresh_markdown()
    print(f"Refreshed {SOURCE_MD.relative_to(ROOT)} ({len(text.splitlines())} lines)")
    blocks = parse_markdown(text)

    use_pandoc = not args.no_pandoc
    if use_pandoc and pandoc(SOURCE_MD, OUT_DOCX, []):
        print(f"DOCX via pandoc: {OUT_DOCX.relative_to(ROOT)}")
    else:
        build_docx_python(blocks, OUT_DOCX)
        print(f"DOCX via python-docx: {OUT_DOCX.relative_to(ROOT)}")

    engine = next((e for e in PDF_ENGINES if shutil.which(e)), None)
    if use_pandoc and engine and pandoc(SOURCE_MD, OUT_PDF, [f"--pdf-engine={engine}", "-V", "geometry:margin=2cm"]):
        print(f"PDF via pandoc ({engine}): {OUT_PDF.relative_to(ROOT)}")
    else:
        build_pdf_python(blocks, OUT_PDF)
        print(f"PDF via fpdf2: {OUT_PDF.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
```

### `README.md`

````markdown
# MCP Workbench

A minimalist, self-contained workbench for **learning the Model Context Protocol (MCP) by watching it**.
It contains a tiny MCP server, an MCP client, a wiretap that records every protocol message, and a
one-screen web UI that shows those messages as they cross the wire.

* **Spec revision:** MCP `2026-07-28` (stateless core: `server/discover`, no `initialize`, no session).
* **SDK:** official MCP Python SDK v2, `mcp==2.4.0`. The SDK builds every JSON-RPC message; nothing is hand-rolled.
* **Transports:** stdio and Streamable HTTP, from the same server code, chosen by a flag.
* **Air-gap ready:** one runtime dependency (`mcp`), no CDNs, fonts, telemetry or remote assets, no npm, no build step.

> Week 1 has **no authentication**. Everything binds to `127.0.0.1` by default and prints a loud warning otherwise.

---

## Quickstart (Windows PowerShell)

```powershell
cd C:\Users\<you>\projects\mcp-workbench
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = "utf-8"

python -m pip install -r requirements.lock      # runtime (exact pins)
python -m pip install -e . --no-deps            # the workbench package itself
python -m pip install -r requirements-dev.lock  # optional: tests and hand-off tooling
python -m pip install -r requirements-llm.lock  # optional: model-driven scenario runs (slice 3)

python -m pytest                                # 100 tests, about 50 seconds
python -m workbench                             # UI at http://127.0.0.1:8700
```

On Linux use `python3.12 -m venv .venv` and `source .venv/bin/activate`; everything else is identical.

### Without the UI

```powershell
# Server on its own (Streamable HTTP)
python -m workbench.server --transport http --host 127.0.0.1 --port 8765

# Client: the stdio form launches the server itself as a subprocess
python -m workbench.client --transport stdio tools
python -m workbench.client --transport stdio --trace call define_mcp_term --term "tools/call"
python -m workbench.client --transport http --url http://127.0.0.1:8765/mcp --trace call define_mcp_term --term _meta
```

`--trace` prints every message (to stderr) as it is sent or received.

The server command and `python -m workbench` both keep running in the window that started them
(press `Ctrl+C` to stop), so that window gives you no prompt back. Run each in its own PowerShell
window or tab (Windows Terminal: `Ctrl+Shift+T`), or let the UI start the HTTP server for you with
**Start local HTTP server**.

---

## Using the UI

1. **Connect.** Choose *stdio* (the UI launches the server as a child process) or *Streamable HTTP*
   (enter a URL, or press **Start local HTTP server** to run one on port 8765), then **Connect**.
   The status pill shows the negotiated protocol version.
2. **Call a tool.** Tools come from `tools/list`. The argument editor is pre-filled from the
   tool's `inputSchema`. Press **Run** (or `Ctrl+Enter`). The result shows `isError`, the text a
   model would read, and the raw `CallToolResult`.
3. **Read the trace.** Every message appears live. Click an entry (or Tab to it and press Enter) to see
   the raw JSON-RPC message and, for HTTP, request/response headers. HTTP requests carry badges for
   `Mcp-Method` and `Mcp-Name`. **Clear** empties the pane; **Export trace** downloads JSON Lines.

---

## Architecture

```
          browser (plain HTML/CSS/JS, polls /api/trace)
                         |  JSON over HTTP (127.0.0.1:8700)
  +----------------------v----------------------------+
  |  workbench.ui   (the MCP *host*, Starlette)       |
  |     LiveConnection --> mcp.Client  (the *client*) |
  |                          |                        |
  |              workbench.trace wiretap              |  records every message
  |               (stream pumps + httpx2 hooks)       |  -> ring buffer + traces/*.jsonl
  |                          |                        |
  |          SDK transport: stdio_client | streamable_http_client
  +--------------------------|------------------------+
             stdio (subprocess pipes)  or  HTTP POST /mcp
  +--------------------------v------------------------+
  |  workbench.server  (MCPServer, the *server*)      |
  |     tool: define_mcp_term  ->  glossary.json      |
  +---------------------------------------------------+
```

| Package | MCP role | Key SDK v2 API |
|---|---|---|
| `workbench/server/` | server | `mcp.server.MCPServer`, `@mcp.tool()`, `ToolError`, `mcp.run(transport=...)` |
| `workbench/client/` | client | `mcp.Client`, `client.protocol_version`, `list_tools()`, `call_tool()` |
| `workbench/trace/` | observer | `stdio_client`, `streamable_http_client(url, http_client=...)`, `httpx2` event hooks |
| `workbench/ui/` | host | Starlette + Uvicorn (both already installed by `mcp`) |

### How each transport works

**stdio.** The client starts the server as a subprocess (`sys.executable -m workbench.server --transport stdio`)
and writes one JSON-RPC message per line to its stdin; the server answers on stdout. The server must never
print anything else to stdout (logs go to stderr). There are no headers and no status codes: the message
*is* the whole story. Closing stdin shuts the server down.

**Streamable HTTP.** The server listens on one endpoint (`http://127.0.0.1:8765/mcp`). The client POSTs each
JSON-RPC message; the server answers with JSON (or an SSE stream). At 2026-07-28 each POST carries:

| Header | Example | Purpose |
|---|---|---|
| `MCP-Protocol-Version` | `2026-07-28` | must equal `_meta["io.modelcontextprotocol/protocolVersion"]` in the body |
| `Mcp-Method` | `tools/call` | lets gateways route without parsing JSON |
| `Mcp-Name` | `define_mcp_term` | on `tools/call`, `prompts/get`, `resources/read` |

There is no `Mcp-Session-Id` on the 2026 path: every request stands alone, so any replica can serve it.
On a loopback bind the SDK enables DNS-rebinding protection (only `Host: 127.0.0.1/localhost` accepted).
Binding to any other address prints a warning; for intranet use see the week-5 roadmap.

---

## Reading the trace

Connecting in the UI and running one tool call produces six messages over either transport. (With the CLI `call` command, `tools/list` comes *after* `tools/call`: the SDK fetches the tool's `outputSchema` so it can validate `structuredContent`.)

| # | Dir | Kind | Method | What it teaches |
|---|---|---|---|---|
| 1 | → | request | `server/discover` | replaces the old `initialize` handshake; carries version + capabilities in `_meta` |
| 2 | ← | response | `server/discover` | `supportedVersions`, `capabilities`, `instructions`, `serverInfo` in `_meta`, `resultType: "complete"` |
| 3 | → | request | `tools/list` | the client asks what tools exist |
| 4 | ← | response | `tools/list` | name, description, `inputSchema`, `outputSchema`, plus `ttlMs`/`cacheScope` cache hints |
| 5 | → | request | `tools/call` | `params.name` + `params.arguments`; over HTTP, `Mcp-Name: define_mcp_term` |
| 6 | ← | response | `tools/call` | `content` (for the model), `structuredContent` (for code), `isError` |

Rules of thumb: a **request** has an `id` and gets exactly one **response** with the same `id`; a
**notification** has no `id` and gets no reply (over HTTP the server just answers `202`, shown as `http-ack`).
An unknown term comes back as a normal response with `isError: true` (a *tool* error the model can read),
not a JSON-RPC `error` (which would mean the *request* was rejected).

Every record (UI, export, and `traces/<timestamp>.jsonl`) has this shape:

```json
{
  "seq": 5, "ts": "2026-12-20T17:57:02.317Z",
  "direction": "client->server", "transport": "http",
  "kind": "request", "method": "tools/call", "id": 3,
  "protocol_version": "2026-07-28",
  "payload": { "jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": { "...": "..." } },
  "http": {
    "method": "POST", "url": "http://127.0.0.1:8765/mcp", "status": null,
    "request_headers": { "...": "..." }, "response_headers": null,
    "mcp_headers": { "MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/call", "Mcp-Name": "define_mcp_term" }
  }
}
```

`http` is `null` on stdio. Responses inherit `method` and `protocol_version` from their request.
`Authorization`/`Cookie` header values are always redacted. `traces/` is gitignored.

### How the wiretap hooks in

SDK v2's `Client` accepts any transport, meaning any async context manager yielding `(read, write)` message streams.
The wiretap wraps the SDK's own transport and forwards messages through two small pump tasks, recording
a copy of each. For HTTP headers it uses `httpx2` event hooks on the `AsyncClient` passed to
`streamable_http_client(url, http_client=...)`. The alternatives (a proxy, server middleware, a custom
httpx2 transport) are discussed in `workbench/trace/transport.py`.

---

## The `define_mcp_term` tool

* **Input:** `{"term": "<string>"}` (case, spaces, hyphens and underscores are ignored; aliases accepted).
* **Output:** `structuredContent` = `{term, category, definition, spec_reference, see_also}`.
* **Unknown term:** `isError: true` with text like
  `Unknown MCP term 'tool/cal'. Did you mean: 'tools/call', 'tools/list', 'Tool'?`
* **Glossary:** `workbench/server/glossary.json`, 27 terms checked against the 2026-07-28 spec text.

The tool's name, description and argument description are written for an LLM reader: what it does,
when to use it, what comes back and how to recover from an error.

---

## The `server_status` tool: why stdio and HTTP differ

Both transports serve the same tools, so the tool list alone cannot show the difference. What differs
is **who owns the server process and how long it lives**. `server_status` makes that visible. It takes
no arguments and returns:

| Field | Meaning |
|---|---|
| `transport` | `stdio` or `http` (the server's `--transport` flag) |
| `process_id` | the server's operating-system process ID |
| `started_at`, `uptime_seconds` | when this server process started, and how long ago |
| `tool_calls_served` | tool calls this process has served, from every client, including this one |
| `lifecycle` | one sentence explaining what the transport means for the process |

**Try it in the UI** (one window is enough):

1. Choose **Streamable HTTP**, press **Start local HTTP server**, then **Connect**. Pick `server_status`
   and press **Run** twice. `tool_calls_served` goes 1, 2.
2. **Disconnect** and **Connect** again, then **Run**. Same `process_id`, and the count carries on at 3:
   the server outlived the connection.
3. From a second PowerShell window, call it as a different client. The count is now 4: both clients
   share one process.

   ```powershell
   python -m workbench.client --transport http --url http://127.0.0.1:8765/mcp call server_status
   ```
4. Switch to **stdio** and repeat. Every **Connect** launches a new server process: a new `process_id`,
   and `tool_calls_served` starts again at 1. Nobody else can reach that process.

| | stdio | Streamable HTTP |
|---|---|---|
| Who starts the server | the client, as a child process | you (or the UI's button), on its own |
| Clients per server process | exactly one | any number that can reach the URL |
| Lifetime | ends when the client disconnects | outlives every connection |
| In-memory data | private to one client, lost on disconnect | shared by every client |

Spec 2026-07-28 made the **protocol** stateless: no `initialize` handshake, no `Mcp-Session-Id`.
That does not make the **server** stateless. A process can still keep data, such as this counter.
Over HTTP that data is shared by every client, so anything per-user must be keyed by the caller
(week 5 adds authorization for that). Over stdio it is private by construction.

The tool reports only harmless facts. It never returns user names, environment variables or file
paths, because a tool result is sent to the language model. (A stdio server runs as you and inherits
your environment; that is a reason to be careful what any stdio tool returns.)

---

## Synthetic directorate scenario: agents talking to agents

In August 2026 DIA's chief AI officer described a combatant command where a collection-management agent
talks to operations and fires (J3), contested logistics (J4), plans (J5) and C4/cyber (J6) agents, with a
human *in* the loop for irreversible actions and *on* the loop elsewhere. `workbench.scenario` builds that,
in miniature, on MCP. Each agent's own reasoning is plain Python, so every message is reproducible and you can
watch the protocol. Who decides *which* calls to make is your choice: a fixed storyline, or a language model
working through the same approval gate (see *Model-driven runs* below).

**In the browser:** run `python -m workbench`, open the **Scenario** tab and press **Start scenario**. The page
draws one swimlane per participant (HOST, J2-J6) and one arrow per `tools/call` as it happens, with the host's
approval mode on each HOST call, beside the narrative. At the irreversible step the run stops and the
**decision panel** shows the nomination with J2's likelihood, confidence, its drivers, the evidence table and
the items set aside; enter your name or role and press **Approve**, **Reject** or **Leave pending**. By default
the agents run behind the policy gateway (see *Identity and the gateway* below); tick the probe option to see
the calls it refuses. After the run, **Integrity checks** shows that your decision was signed and verified,
and whether each participant's trace still verifies (slice 4b). The agents stay up afterwards. Behind the
gateway, the Workbench tab is an unsigned client and is refused (HTTP 403); untick the gateway option, run
again, and you can connect the Workbench tab to `http://127.0.0.1:8802/mcp` (J2) and see, for example, that
UAS-2 is now on NAI-04. **Stop agents** (or
closing the UI) shuts them down.

**From the command line:**

```powershell
python -m workbench.scenario run                     # start J2-J6, run the storyline, ask you to decide, stop them
python -m workbench.scenario run --decision reject --approver "Watch officer"   # unattended
python -m workbench.scenario run --probe              # slice 4a: then make four calls that must be refused
python -m workbench.scenario run --no-gateway         # slices 1-3 behaviour: no identities, direct ports
python -m workbench.trace verify traces\scenario\<run>   # slice 4b: check every trace file's hash chain
python -m workbench.scenario up --no-gateway          # keep J2-J6 running (Ctrl+C) to explore them from the UI
python -m workbench.scenario world                   # print the synthetic world as JSON
```

**Everything is synthetic** and marked `SYNTHETIC // UNCLASSIFIED // EXERCISE ONLY` on every record and every
tool result: fictional countries (Blueland, Redland, Grayland), a fictional 20 km grid instead of real
coordinates, notional units, and generated mission names that always start `EX` (e.g. `EX HOLLOW LANTERN`).
The world is generated from a seed, so the same code produces the same world anywhere, with no data files.

**All-source feeds with data-quality ratings.** Reports cover HUMINT, SIGINT, GEOINT, MASINT and OSINT, each
rated on the public Admiralty (NATO) scale: source reliability A-F and information credibility 1-6, plus
collection time, second-hand flags, OSINT origin (for echoes) and influence indicators. Feed quality comes from
J6: a cyber event has degraded the UAS-1 link, so its feed counts for less and it cannot be retasked. The world
deliberately includes stale imagery, a second-hand HUMINT report, three OSINT items that are one story,
a planted influence item and a contradicting report.

**J2 fuses them** (`workbench/scenario/fusion.py`, every constant visible and notional):
weight = reliability x credibility x freshness x second-hand penalty x feed health; echoes count once;
suspected influence items are set aside and listed; likelihood uses the public ICD 203 words (*likely*,
*very likely* ...); analytic confidence (low / moderate / high) depends on how many *independent*
disciplines agree, whether a strong fresh report exists, and whether significant evidence points the other
way. Every assessment lists its drivers and what would change it.

**The agents.** Each directorate is its own MCP server on Streamable HTTP and an MCP client of the others:

| Agent | Port | Tools |
|---|---|---|
| J2 intelligence | 8802 | `list_requirements`, `query_reports`, `get_feed_quality`, `assess_collection_gaps`, `retask_asset`, `all_source_assessment` |
| J3 operations and fires | 8803 | `get_operational_picture`, `request_staff_estimates`, `nominate_for_engagement`, `decide_engagement` |
| J4 contested logistics | 8804 | `list_supply_points`, `check_route_sustainment` |
| J5 plans | 8805 | `get_plan`, `assess_plan_impact` |
| J6 C4 and cyber | 8806 | `list_links`, `get_link_status`, `list_cyber_events` |

HTTP is required here, not a preference: J3, J4 and J5 all ask J2 for assessments, and they must reach *the
same* J2 to see its retasking (the `server_status` lesson). Each call carries a correlation ID and the
caller's name in `_meta` (`io.github.mcp-workbench/correlationId`, `.../callerAgent`); agents pass the ID on,
so the trace files of all six participants join into one chain:

```
  #  from  -> to    tool
  ...
 10  HOST  -> J3    request_staff_estimates(nai_id=NAI-04)
 11  J3    -> J2      all_source_assessment(hypothesis_id=H-1)
 12  J2    -> J6        list_links()
 13  J3    -> J4      check_route_sustainment(route_id=BLUE-2)
 14  J4    -> J2        all_source_assessment(hypothesis_id=H-1)
 ...
```

**The storyline:** J2 assesses a Redland forward logistics node at NAI-04 as *likely, moderate confidence*;
finds the imagery gap (UAS-1 degraded); retasks UAS-2; reassesses *very likely, high confidence*; J3 gathers
J2, J4 (convoy risk on Route BLUE-2) and J5 (decision point DP-2 met); J3 nominates the node; then **the run
stops for a person**, who sees the evidence, the confidence drivers and the items set aside before deciding.

**Human in and on the loop, enforced by the host** (`workbench/scenario/policy.py`). Read-only staff work runs
automatically; retasking and nominating run with the operator notified (*on* the loop); recording an
engagement decision does not run until a person has decided (*in* the loop). The policy is written by the
host's operator: tool annotations are only a fallback, and an unknown tool that is not read-only needs a
human (fail safe). J3 also refuses `decide_engagement` unless the request's `_meta` carries the matching
human approval record. With no person available, the nomination simply stays pending. The decision is
recorded and nothing else happens: no effects are simulated.

### Model-driven runs (slice 3)

In the scripted run the order of calls is fixed. In a model-driven run the host gives a model the
directorates' tools and a task (answer PIR-1, act on J2's collection advice if it helps, gather the staff
estimates, nominate only if the plan's conditions are met) and the **model chooses** what to call and when it
is done. Everything around it stays the same: every call goes through the same host gate, carries the same
correlation ID and appears in the same swimlanes.

```powershell
python -m workbench.scenario run --driver model                          # scripted provider: offline, no key
python -m workbench.scenario run --driver model --provider anthropic     # Anthropic Messages API
python -m workbench.scenario run --driver model --provider openai --base-url https://llm.example.internal/v1 `
    --model <name-your-gateway-serves> --api-key-env ENTERPRISE_LLM_KEY  # any OpenAI-compatible endpoint
```

In the browser, choose **A model, through the same approval gate** on the Scenario tab. The UI reads the
model settings from `WORKBENCH_LLM_*` variables in the environment it was started from (shown on the tab);
nothing about the model or its key ever comes from the browser.

| Setting | Flag | Environment variable | Default |
|---|---|---|---|
| Provider | `--provider` | `WORKBENCH_LLM_PROVIDER` | `scripted` |
| Model | `--model` | `WORKBENCH_LLM_MODEL` | `claude-opus-5-5` for `anthropic`; required for `openai` |
| Endpoint | `--base-url` | `WORKBENCH_LLM_BASE_URL` | the provider's public API |
| Key | `--api-key-env NAME` | `WORKBENCH_LLM_API_KEY_ENV` | the SDK's own lookup (`ANTHROPIC_API_KEY` / `OPENAI_API_KEY`) |
| Effort (Anthropic) | `--effort` | `WORKBENCH_LLM_EFFORT` | `medium`; `none` leaves it out for gateways that reject it |
| Refusal fallbacks (Anthropic) | `--no-fallbacks` | `WORKBENCH_LLM_FALLBACKS=on/off` | on for the Anthropic API, off behind a `--base-url` |
| Turn limit | `--max-turns` | `WORKBENCH_LLM_MAX_TURNS` | 16 |

**Keys.** You name the *variable* that holds the key; the key itself is never a flag, never in a file in the
repository, and never written to a trace or transcript (the tests check this). On the Anthropic API,
**server-side refusal fallbacks** are on by default: if the model declines a turn on policy grounds, the API
retries it on a fallback model inside the same call, and the transcript notes it. A gateway may not support
the beta, so they are off whenever you set `--base-url`; `WORKBENCH_LLM_FALLBACKS=on` turns them back on.

**The guardrails hold with a model in charge:**

* Tools the host reserves for a human (`decide_engagement`) are **never offered** to the model. If a model
  names one anyway, the host refuses before anything is sent, and the host gate and J3 would refuse too.
* Retasking and nominating still run with the operator notified (*on* the loop).
* When the model stops, any nomination goes to **the same human decision** as the scripted run. With no
  nomination there is nothing to decide; a refusal or the turn limit simply ends the run.

**How MCP tools become model tools** (`workbench/scenario/driver.py`): `tools/list` already gives a name,
a description and a JSON Schema, which is what a model API wants. The host prefixes the name with the
directorate (`J2__all_source_assessment`) and the description with its role. The two wire formats then differ
only in the envelope (`workbench/scenario/llm.py`):

| | Anthropic Messages | OpenAI-compatible chat |
|---|---|---|
| Tool definition | `{name, description, input_schema}` | `{type: "function", function: {name, description, parameters}}` |
| Model asks for a call | `tool_use` content block | `message.tool_calls[]`, arguments as a JSON string |
| Host returns the result | `tool_result` block (`tool_use_id`, `is_error`) in a user turn | a `role: "tool"` message (`tool_call_id`) |
| Model declines | `stop_reason: "refusal"` | `message.refusal` |

The `scripted` provider replays the storyline through this same loop with no model and no network, so you can
learn the loop's shape (and run the tests) anywhere. The model's side of the conversation (its text, tool
calls, stop reasons, token usage, refusals and fallbacks) goes to `MODEL/transcript.jsonl` in the run
directory, next to the MCP traces.

**Network:** a model-driven run contacts exactly one extra host, the model endpoint you configure. The
scripted provider contacts none.

### Identity and the gateway (slice 4a)

Without slice 4a, any process that can reach an agent's port can call any of its tools, and the caller's
name in `_meta` is only a claim. Kinney's "zero-trust side" asks for more: every call attributable to a
known agent, and checked against what that agent is allowed to do. Slice 4a adds both, and it is on by
default (`--no-gateway` turns it off).

* **Identity** (`workbench/scenario/identity.py`). Each run generates a random key per participant (HOST,
  J2-J6) and one for the gateway. Keys stay in memory; each agent process receives only its own key and the
  gateway's, through its environment. Every MCP request is signed: an HMAC-SHA256 over the caller's name, a
  timestamp, the HTTP method and path, the `Mcp-Method` and `Mcp-Name` headers and a SHA-256 of the body. A
  different tool, target or argument breaks the signature; a timestamp older than 60 s is refused.
* **The gateway** (`workbench/scenario/gateway.py`, port 8800). All agent traffic goes to
  `http://127.0.0.1:8800/<ROLE>/mcp`. For each request the gateway verifies the signature, checks that
  `Mcp-Method` and `Mcp-Name` match the JSON-RPC body (those headers let infrastructure filter without
  parsing bodies, so a gateway must not trust them blindly), checks that `callerAgent` in `_meta` is the
  signer, applies the access policy, and forwards the request unchanged with its own countersignature.
  Agents refuse any request the gateway did not countersign, so the gateway cannot be bypassed.
* **The access policy** (`workbench/scenario/acl.py`), default deny, owned by the operator:

  | Caller | Target | Allowed tools |
  |---|---|---|
  | HOST | J2-J6 | all (`decide_engagement` only with a human approval record) |
  | J2 | J6 | `list_links`, `get_link_status`, `list_cyber_events` |
  | J3 | J2 / J4 / J5 | `all_source_assessment` / `check_route_sustainment` / `assess_plan_impact` |
  | J4, J5 | J2 | `all_source_assessment` |
  | anything else | | refused |

* **Refusals** are plain HTTP 403 with a JSON reason (the gateway never builds JSON-RPC). Every decision is
  logged to `GATEWAY/decisions.jsonl`; refused calls appear in the hop table and as dashed red rows in the
  swimlanes. `run --probe` (or the Scenario tab's probe option) makes four calls that must fail:

  ```
     P1. J4 (signed) asks J2 to retask an asset: REFUSED (policy: J4 may not call J2.retask_asset)
     P2. an unsigned caller asks J2 for its requirements: REFUSED (identity: unsigned request: no agent identity)
     P3. J3 signs Mcp-Name all_source_assessment but the body calls retask_asset: REFUSED (header mismatch ...)
     P4. HOST (signed) skips the gateway and calls J2's own port: REFUSED (refused by the agent ...)
  ```

Signatures are redacted from every trace, and keys are never written anywhere (the tests check both).
**Teaching limits, on purpose:** shared-secret HMAC rather than certificates (everything runs on one
machine, and it needs only the standard library); no replay cache within the 60 s window; and anyone who can
read a process's environment can read its key. A real deployment would use mutual TLS or a key service.
These are teaching controls in a synthetic exercise, not accredited security.

### Signed approvals and tamper-evident traces (slice 4b)

Slice 4a proves *which agent* sent a request. Two gaps remain: the human approval record that J3 requires is
just JSON that any caller could write, and a trace file can be edited after the fact without anyone noticing.
Slice 4b closes both, using Ed25519 and SHA-256 from the `cryptography` package that the MCP SDK already
installs (no new dependency). It is always on, with or without the gateway.

* **Signed human approvals** (`workbench/scenario/approval.py`). At run start the host (the operator console)
  generates an Ed25519 key pair in memory. J3 receives only the public key, in its environment. When a person
  decides, the host signs the `humanApproval` record in `_meta`:

  ```json
  {"approver": "Watch officer", "decision": "approve", "decided_at": "2026-12-20T17:05:00+00:00",
   "nomination_id": "N-1", "evidence_sha256": "1fc61fef...", "algorithm": "Ed25519",
   "key_fingerprint": "ed25519:4dca4b8a5af26220", "signature": "zYluvoa0..."}
  ```

  `evidence_sha256` is a hash of the evidence the person was shown (canonical JSON of the nomination's
  `evidence`). `decide_engagement` in J3 verifies the signature with the public key, checks that
  `nomination_id`, `decision` and `approver` equal the call's arguments, and recomputes the evidence hash from
  the nomination it holds. Any difference is a refusal with the reason: no record, an unsigned record, another
  key, an altered record, a call that differs from what was signed, or different evidence. J3 can check an
  approval but never make one, and a model cannot make one either (the private key is not in any tool or
  prompt). The decision record in J3 and `summary.json` keep the signature, the key fingerprint and the
  evidence hash; the private key is never written anywhere (the tests check this). With `up`, nobody holds the
  private key, so `decide_engagement` cannot be called by hand.
* **Hash-chained traces** (`workbench/trace/chain.py`). Every record that `TraceRecorder` writes, and every
  line of `GATEWAY/decisions.jsonl` and `MODEL/transcript.jsonl`, gains two fields: `prev_hash` (the previous
  record's `hash`; 64 zeros for the first) and `hash` (SHA-256 of the record's canonical JSON: sorted keys, no
  whitespace, every field except `hash`). Each hash covers the one before it, so changing, deleting or
  reordering any record breaks the chain from that point.

  ```powershell
  python -m workbench.trace verify traces\scenario\20261220T232537Z
  ```
  ```
  OK      traces\scenario\20261220T232537Z\GATEWAY\decisions.jsonl  OK (76 records)
  OK      traces\scenario\20261220T232537Z\HOST\20261220T232538_453958Z.jsonl  OK (56 records)
  FAILED  traces\scenario\20261220T232537Z\J2\20261220T232538_027589Z.jsonl  FAILED at seq 5: edited. The record's content no longer matches its hash.
  6 of 7 file(s) verified.
  ```

  Arguments are files or directories. The command reports the first seq that fails and why: **edited** (the
  content does not match its hash, or the record was re-hashed and the next one still links to the original),
  **removed** (a seq is missing) or **reordered** (a seq appears out of place). Exit status 0 means every file
  verified. `run` and the Scenario tab run the same check per participant at the end of each run and store
  it in `summary.json` as `trace_verification`.

**Teaching limits, on purpose:** the key stands for the operator console, not for a named person (that needs a
smart card or similar), and it is only as safe as the host process. A hash chain detects edits by someone who
does not recompute it; anyone who can rewrite the whole file can recompute every hash, and cutting records off
the end leaves a shorter chain that still verifies. Real systems sign the latest hash or copy it to a place
the writer cannot change. These are teaching controls in a synthetic exercise, not accredited security; have
your security officer review any use beyond that.

### Run directory

Each run writes `traces/scenario/<timestamp>/`: one trace directory per participant (`HOST`, `J2` ... `J6`),
each agent's log, `hops.txt`, `summary.json` (assessments, approvals, the decision with its signature and who
made it, and each participant's trace check) and, for a
model-driven run, `MODEL/transcript.jsonl`. With the gateway: `GATEWAY/decisions.jsonl` and `GATEWAY.log`;
with `--probe`, the probes' own trace in `PROBE/`.

Before you take this into a secure network, have your security officer review it. It is fictional and
uses only public doctrine terms, but it does depict a notional staff workflow.

---

## Dependencies and air-gap notes

| | Packages | Why |
|---|---|---|
| Runtime | `mcp==2.4.0` and its 27 transitive pins in `requirements.lock` | The SDK already brings Starlette, Uvicorn, httpx2, anyio, pydantic and `cryptography`, which the UI, trace and slice 4b's Ed25519 signatures reuse. **No other runtime dependency was added.** |
| Dev only | `pytest`, `python-docx`, `fpdf2` (+ pins in `requirements-dev.lock`) | Tests and the hand-off document build. `colorama` is pulled in by pytest on Windows only. |
| Optional: model-driven runs | `anthropic==2.23.0`, `openai==3.74.1` (+ `jiter`, `sniffio`, `docstring_parser` in `requirements-llm.lock`; extras `.[anthropic]`, `.[openai]`, `.[llm]`) | Only for `--driver model` with a real model. The official SDKs handle authentication, retries, timeouts and response types for each API; hand-writing those HTTP calls would be more code to review and get wrong. Both reuse the `httpx2`, `anyio` and `pydantic` that `mcp` already installs, so they add five packages. Install only the one your enterprise endpoint speaks. Everything else, including the scripted provider and the tests that need no SDK, works without them. |

Everything was resolved for CPython 3.12 on `win_amd64` and Linux x86_64 (binary wheels exist for both).
At run time the only network traffic is to the MCP endpoint you configure (and, for a model-driven run, the
model endpoint you configure); the UI opens your local browser.

## Project layout

```
workbench/
  __init__.py  __main__.py  netutil.py
  server/   __main__.py  app.py  glossary.py  glossary.json  status.py
  scenario/ __main__.py  world.py  fusion.py  agents.py  policy.py  vignette.py  hops.py  processes.py  runner.py
            llm.py  driver.py  identity.py  acl.py  gateway.py  probes.py  approval.py
  client/   __main__.py  connection.py
  trace/    __main__.py  recorder.py  transport.py  chain.py
  ui/       app.py  static/{index.html, style.css, app.js}
tests/      conftest.py  e2e_helpers.py  test_glossary.py  test_e2e_stdio.py  test_e2e_http.py  test_trace.py
            test_server_status.py  test_scenario.py  test_llm.py  fake_llm.py  test_gateway.py
            test_approval_trace.py  test_ui.py
scripts/    build_handoff.py  smoke_inmemory.py
docs/handoff/  MCP_Workbench_Handoff.{md,docx,pdf}
```

---

## Roadmap

**Week 2: VS Code as a second client.** Point VS Code at the same server and compare its traffic.
VS Code's MCP configuration changed in late 2026: current releases read a portable workspace-root `.mcp.json`
(top-level `mcpServers`), while `.vscode/mcp.json` (top-level `servers`) is now the deprecated "Local harness"
format. Older VS Code builds in the enclave may only understand the second form. Use absolute paths.

```jsonc
// .mcp.json (current VS Code / Copilot portable format)
{
  "mcpServers": {
    "mcp-workbench-stdio": {
      "type": "stdio",
      "command": "C:\\path\\to\\mcp-workbench\\.venv\\Scripts\\python.exe",
      "args": ["-m", "workbench.server", "--transport", "stdio"],
      "cwd": "C:\\path\\to\\mcp-workbench",
      "env": { "PYTHONIOENCODING": "utf-8" }
    },
    "mcp-workbench-http": { "type": "http", "url": "http://127.0.0.1:8765/mcp" }
  }
}
```

```jsonc
// .vscode/mcp.json (older VS Code, "servers" format)
{
  "servers": {
    "mcp-workbench-stdio": {
      "type": "stdio",
      "command": "${workspaceFolder}\\.venv\\Scripts\\python.exe",
      "args": ["-m", "workbench.server", "--transport", "stdio"],
      "cwd": "${workspaceFolder}",
      "env": { "PYTHONIOENCODING": "utf-8" }
    },
    "mcp-workbench-http": { "type": "http", "url": "http://127.0.0.1:8765/mcp" }
  }
}
```

**Scenario slices.** Slice 1 (scripted agents and the command line), slice 2 (the Scenario tab with
live swimlanes and the decision panel) and slice 3 (a model choosing the calls through the same host policy,
with Anthropic and OpenAI-compatible adapters) and slice 4a (an identity per agent and a default-deny gateway
on `Mcp-Method`/`Mcp-Name`) and slice 4b (human approvals signed by the host and verified by J3, and
hash-chained traces with a `verify` command) are done.

**Week 3: an agent loop with a model toggle, for any server.** The scenario's slice 3 already contains the
loop (`tools/list` → give the tools to a model → run each call with `tools/call` → return the results →
repeat) and both adapters (`workbench/scenario/llm.py`, `driver.py`; the wire formats are compared in
*Model-driven runs* above). Week 3 brings them to the plain workbench: point a model at any MCP server from the
UI and watch each model turn beside the protocol trace. The model endpoint stays the only extra network host.

**Week 4: resources and prompts.** Add `@mcp.resource()` (e.g. `glossary://terms/{term}`) and `@mcp.prompt()`
(e.g. "quiz me on MCP"), and watch `resources/read` (with `Mcp-Name` = the URI) and `prompts/get`.

**Week 5: intranet deployment with authorization.** Bind to a real host name with a `TransportSecuritySettings`
allowlist, add TLS and OAuth-based authorization (the SDK's `token_verifier`/`AuthSettings`), and keep the trace redaction.

**Deliberately avoided:** roots, sampling and protocol logging are **deprecated in 2026-07-28** (SEP-2577), and
server-initiated requests are gone (replaced by multi round-trip `InputRequiredResult`). The roadmap does not build
on them: pass paths as tool arguments instead of roots, call the LLM from the host instead of sampling, and log to
stderr or OpenTelemetry instead of MCP logging.

---

## Hand-off package

`docs/handoff/MCP_Workbench_Handoff.md` (with `.docx` and `.pdf` renderings from `scripts/build_handoff.py`) lets a smaller
model in an air-gapped VS Code rebuild this project stage by stage, with the full source as an appendix.

`docs/handoff/MCP_Workbench_Spec.md` is the compact alternative: a three-page build specification
(purpose, source article, constraints, components, guardrails) that leaves the implementation to the model.
Use it as the first prompt and keep the detailed hand-off as reference.

```powershell
python scripts/build_handoff.py
```

## Troubleshooting

* **Garbled characters / `UnicodeEncodeError` on Windows:** `$env:PYTHONIOENCODING = "utf-8"`.
* **Port already in use:** another server or UI is running; use `--port`, or connect to the running one.
* **`Activate.ps1 cannot be loaded`:** `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
* **stdio connection fails immediately:** run `python -m workbench.server --transport stdio` yourself; it
  should sit silently waiting for input (Ctrl+C to quit). A traceback there is the real error.
* **HTTP `421 Misdirected Request`:** the Host header is not in the server's allowlist (DNS-rebinding guard).

More in the hand-off document's troubleshooting section.
````

The test files are listed verbatim in Section 7.

<!-- END:APPENDIX -->

---

## 9. Troubleshooting

**Windows console encoding.** `UnicodeEncodeError: 'charmap' codec can't encode character` or garbled
arrows: run `$env:PYTHONIOENCODING = "utf-8"` in the session (or set it as a user environment variable).
The stdio server child already receives it through `StdioServerParameters(env=...)`.

**PowerShell will not activate the venv.** `Activate.ps1 cannot be loaded because running scripts is disabled`:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then reopen PowerShell. Or skip activation and call
`.\.venv\Scripts\python.exe` directly.

**`python` not found.** Outside the venv only `py -3.12` exists. Activate the venv first; inside it `python` is the venv interpreter.

**Port conflicts.** `[WinError 10048]` / `address already in use`, or the UI's "Port 8765 is already in use":
another server is running. Find it with `Get-NetTCPConnection -LocalPort 8765 | Select OwningProcess`
then `Stop-Process -Id <pid>` (Linux: `ss -ltnp | grep 8765`). Or pick another port with `--port`.
Tests always use free ports, so they do not conflict with a running workbench.

**Subprocess paths.** The stdio server is started with `sys.executable` (the venv's python) and
`cwd`/`PYTHONPATH` set to the project root, so it works without `pip install -e .`. If you see
`No module named workbench`, check that `workbench/` sits directly under the project root and that you
are not running a different Python. Never use bare `python` or a `.ps1` wrapper as the command.

**stdio connection fails at once.** Run `python -m workbench.server --transport stdio` yourself. It should print
nothing and wait (Ctrl+C to stop). A traceback is the real error. Anything printed to stdout by the server
corrupts the protocol: log to stderr only.

**HTTP 421 Misdirected Request.** The server's DNS-rebinding guard rejected the `Host` header. Use
`127.0.0.1` or `localhost` in the URL, or (week 5) configure `TransportSecuritySettings(allowed_hosts=[...])`.

**UI returns 400 "Invalid host header".** Open the UI as `http://127.0.0.1:8700`, not via another host name.

**`ModuleNotFoundError: httpx`.** SDK v2 uses `httpx2`. Replace imports; do not install `httpx`.

**`TypeError: MCPServer.__init__() got an unexpected keyword argument 'port'`.** Transport options belong in `run()`.

**`ImportError: cannot import name 'FastMCP'`.** v1 code. Use `from mcp.server import MCPServer`.

**pytest says "async def functions are not natively supported".** The test lacks `@pytest.mark.anyio`, or
`conftest.py` (with the `anyio_backend` fixture) is missing.

**Corporate TLS.** httpx2 verifies against the OS trust store via `truststore`. If an intranet HTTPS MCP
server uses a private CA, install the CA in the Windows certificate store, or set `SSL_CERT_FILE`.

**Linux differences.** Use `python3.12 -m venv .venv` and `source .venv/bin/activate`; set variables with
`export PYTHONIOENCODING=utf-8`; replace `Invoke-RestMethod` with `curl -s -H "Content-Type: application/json" -d '{"transport":"stdio"}' http://127.0.0.1:8700/api/connect`.
Paths, commands and tests are otherwise identical; `colorama` is not installed.

**Traces fill the disk.** Each run appends to `traces/<timestamp>.jsonl`; delete old files freely (the folder is gitignored).
