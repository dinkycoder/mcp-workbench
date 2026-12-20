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
