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
