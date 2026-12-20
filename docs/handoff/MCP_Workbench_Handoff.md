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
`python -m pytest` reports **52 passed**.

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

---

## 3. File tree

```text
mcp-workbench/
  .gitignore
  pyproject.toml
  requirements.lock
  requirements-dev.lock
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
      recorder.py                TraceRecorder: ring buffer + JSONL
      transport.py               wiretap, httpx2 hooks, traced_stdio/traced_http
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
  workbench/trace/__init__.py, workbench/trace/recorder.py, workbench/trace/transport.py
Requirements:
- recorder.TraceRecorder(capacity=2000, trace_dir=Path.cwd()/"traces"): thread-safe deque ring buffer,
  appends each record as one JSON line to traces/<UTC timestamp>.jsonl (trace_dir=None disables the file),
  record(...) builds the record schema in Section 5.4, snapshot(since), clear(), export_jsonl(),
  add_listener(fn), last_seq. classify(): request / notification / response / error.
  A response inherits method and protocol_version from the request with the same id.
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
STAGE 7 - Full test suite.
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

---

## 5. Interface contracts

### 5.1 Command lines and ports

| Command | Flags | Defaults |
|---|---|---|
| `python -m workbench.server` | `--transport stdio\|http`, `--host`, `--port`, `--path` | `stdio`, `127.0.0.1`, `8765`, `/mcp` |
| `python -m workbench.client` | `--transport stdio\|http`, `--url`, `--trace`, `--no-trace-file`; subcommands `info`, `tools`, `call NAME [JSON] [--term T]` | `stdio`, `http://127.0.0.1:8765/mcp` |
| `python -m workbench` | `--host`, `--port`, `--no-browser` | `127.0.0.1`, `8700` |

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

from workbench.netutil import find_free_port, port_is_open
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
) -> Any:
    """Return a traced SDK transport for ``Client``. Nothing connects until ``async with``."""
    if transport == "stdio":
        return traced_stdio(recorder, stdio_params)
    if transport == "http":
        if not url:
            raise ValueError("The http transport needs a URL, e.g. http://127.0.0.1:8765/mcp")
        return traced_http(recorder, url)
    raise ValueError(f"Unknown transport {transport!r}; use 'stdio' or 'http'.")


@asynccontextmanager
async def connect(
    transport: TransportChoice,
    recorder: TraceRecorder,
    *,
    url: str | None = None,
    stdio_params: StdioServerParameters | None = None,
    read_timeout_seconds: float = 30.0,
) -> AsyncIterator[Client]:
    """Open a traced MCP connection and yield the connected ``Client``."""
    target = make_transport(transport, recorder, url=url, stdio_params=stdio_params)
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
      }
    }

The recorder keeps the newest records in an in-memory ring buffer (for the
UI) and appends every record to ``traces/<timestamp>.jsonl`` (for later).
"""

from __future__ import annotations

import json
import threading
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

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
            self._buffer.append(record)
            if self.file_path is not None:
                with self.file_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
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
    secret = {"authorization", "cookie", "proxy-authorization"}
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
async def traced_http(recorder: TraceRecorder, url: str) -> AsyncIterator[tuple[Any, Any]]:
    """A Streamable HTTP transport whose traffic and headers are recorded."""
    correlator = HttpCorrelator(recorder)
    async with httpx2.AsyncClient(
        timeout=HTTP_TIMEOUT,
        event_hooks={"request": [correlator.on_request], "response": [correlator.on_response]},
    ) as http_client:
        inner = streamable_http_client(url, http_client=http_client)
        # Outgoing messages are recorded by the request hook (with headers),
        # so the pump must not record them a second time.
        async with wiretap(inner, recorder, "http", record_outgoing=False, http_correlator=correlator) as streams:
            yield streams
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
        self.task_group: anyio.abc.TaskGroup | None = None
        self.lock = anyio.Lock()  # one connect/disconnect at a time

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
    <div id="status" class="status" role="status" aria-live="polite">Not connected</div>
  </header>

  <main class="layout">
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

refreshStatus();
pollTrace();
setInterval(refreshStatus, 5000);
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
    "tests/test_ui.py",
]

APPENDIX_FILES = [
    ".gitignore",
    "pyproject.toml",
    "requirements.lock",
    "requirements-dev.lock",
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
    "workbench/trace/recorder.py",
    "workbench/trace/transport.py",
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

python -m pytest                                # 52 tests, about 10 seconds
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

## Dependencies and air-gap notes

| | Packages | Why |
|---|---|---|
| Runtime | `mcp==2.4.0` and its 27 transitive pins in `requirements.lock` | The SDK already brings Starlette, Uvicorn, httpx2, anyio and pydantic, which the UI and trace reuse. **No other runtime dependency was added.** |
| Dev only | `pytest`, `python-docx`, `fpdf2` (+ pins in `requirements-dev.lock`) | Tests and the hand-off document build. `colorama` is pulled in by pytest on Windows only. |

Everything was resolved for CPython 3.12 on `win_amd64` and Linux x86_64 (binary wheels exist for both).
At run time the only network traffic is to the MCP endpoint you configure; the UI opens your local browser.

## Project layout

```
workbench/
  __init__.py  __main__.py  netutil.py
  server/   __main__.py  app.py  glossary.py  glossary.json  status.py
  client/   __main__.py  connection.py
  trace/    recorder.py  transport.py
  ui/       app.py  static/{index.html, style.css, app.js}
tests/      conftest.py  e2e_helpers.py  test_glossary.py  test_e2e_stdio.py  test_e2e_http.py  test_trace.py
            test_server_status.py  test_ui.py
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

**Week 3: an agent loop with a model toggle.** A host-side loop: `tools/list` → give the tools to a model →
run each tool call with `tools/call` → return results → repeat. One thin adapter per provider translates the MCP tool shape:

| | Tool definition | Model asks for a call | Host returns the result |
|---|---|---|---|
| Claude Messages API (`claude-haiku-5-5`) | `{name, description, input_schema}` (MCP `inputSchema` as-is) | `tool_use` content block `{id, name, input}` | `tool_result` block `{tool_use_id, content, is_error}` in the next user message |
| OpenAI tool calling (small model) | `{type: "function", function: {name, description, parameters}}` | `tool_calls[]` with JSON-string `arguments` | a `role: "tool"` message with `tool_call_id` |

The enterprise LLM endpoint will be the only extra network host, configured explicitly.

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
