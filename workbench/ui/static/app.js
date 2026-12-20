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
