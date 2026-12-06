# ruff: noqa: E501
"""Self-contained zero-npm browser Incident Lab UI served at GET /lab."""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["incident-lab"])

INCIDENT_LAB_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AIOps Frontier — Incident Lab</title>
  <style>
    :root {
      --bg: #0b1020;
      --panel: #121933;
      --panel-alt: #182142;
      --border: #27325c;
      --text: #e6ecf8;
      --muted: #93a2c7;
      --accent: #5b8cff;
      --accent-hover: #7aa3ff;
      --green: #22c55e;
      --green-bg: rgba(34, 197, 94, 0.14);
      --amber: #f59e0b;
      --amber-bg: rgba(245, 158, 11, 0.16);
      --red: #ef4444;
      --red-bg: rgba(239, 68, 68, 0.16);
      --purple: #a855f7;
      --purple-bg: rgba(168, 85, 247, 0.16);
      --cyan: #06b6d4;
      --cyan-bg: rgba(6, 182, 212, 0.16);
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: var(--sans);
      font-size: 14px;
      line-height: 1.5;
    }

    header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 16px 24px;
      background: #0e152b;
      border-bottom: 1px solid var(--border);
      position: sticky;
      top: 0;
      z-index: 20;
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
    }

    .brand-dot {
      width: 10px;
      height: 10px;
      border-radius: 50%;
      background: var(--amber);
      box-shadow: 0 0 10px var(--amber);
    }

    .brand h1 {
      margin: 0;
      font-size: 17px;
      font-weight: 700;
      letter-spacing: 0.2px;
    }

    .brand span {
      font-size: 12px;
      color: var(--muted);
    }

    .header-right {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }

    .pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 11px;
      border-radius: 999px;
      background: var(--panel);
      border: 1px solid var(--border);
      font-size: 12px;
      color: var(--text);
    }

    .pill strong { color: var(--muted); font-weight: 500; }
    .pill.ok { border-color: rgba(34, 197, 94, 0.45); background: var(--green-bg); }
    .pill.warn { border-color: rgba(245, 158, 11, 0.45); background: var(--amber-bg); }
    .pill.err { border-color: rgba(239, 68, 68, 0.45); background: var(--red-bg); }

    a.btn-link {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      text-decoration: none;
      padding: 6px 12px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 600;
      background: var(--accent);
      color: #081024;
      border: 1px solid var(--accent);
    }

    a.btn-link:hover { background: var(--accent-hover); }

    .container {
      max-width: 1440px;
      margin: 0 auto;
      padding: 20px 24px 48px;
      display: flex;
      flex-direction: column;
      gap: 20px;
    }

    .top-grid {
      display: grid;
      grid-template-columns: 1.2fr 1fr;
      gap: 16px;
    }

    @media (max-width: 980px) {
      .top-grid { grid-template-columns: 1fr; }
    }

    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
    }

    .card-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 12px;
    }

    .card-header h2 {
      margin: 0;
      font-size: 15px;
      font-weight: 700;
    }

    .badge {
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--panel-alt);
      border: 1px solid var(--border);
      color: var(--muted);
      font-family: var(--mono);
    }

    .badge.active {
      border-color: rgba(239, 68, 68, 0.55);
      background: var(--red-bg);
      color: #fecaca;
    }

    .badge.ok {
      border-color: rgba(34, 197, 94, 0.45);
      background: var(--green-bg);
      color: #bbf7d0;
    }

    button {
      cursor: pointer;
      border: 1px solid var(--border);
      background: var(--panel-alt);
      color: var(--text);
      padding: 7px 12px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 600;
      transition: background 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
    }

    button:hover:not(:disabled) {
      border-color: var(--accent);
      background: #223060;
    }

    button:disabled { opacity: 0.55; cursor: not-allowed; }

    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #081024;
    }

    button.primary:hover:not(:disabled) {
      background: var(--accent-hover);
      border-color: var(--accent-hover);
    }

    button.danger {
      background: var(--red-bg);
      border-color: rgba(239, 68, 68, 0.55);
      color: #fecaca;
    }

    button.danger:hover:not(:disabled) {
      background: rgba(239, 68, 68, 0.28);
      border-color: var(--red);
    }

    button.warn-btn {
      background: var(--amber-bg);
      border-color: rgba(245, 158, 11, 0.5);
      color: #fde68a;
    }

    input[type="number"], input[type="text"], select {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 5px 8px;
      font-size: 12px;
      font-family: var(--mono);
      width: 100%;
    }

    .presets-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 10px;
    }

    .preset-btn {
      text-align: left;
      padding: 10px 12px;
      display: flex;
      flex-direction: column;
      gap: 4px;
      background: var(--panel-alt);
      border: 1px solid var(--border);
    }

    .preset-btn strong {
      font-size: 13px;
      color: var(--text);
    }

    .preset-btn small {
      font-size: 11px;
      font-weight: 400;
      color: var(--muted);
    }

    .faults-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
      gap: 14px;
    }

    .fault-card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 10px;
    }

    .fault-card.is-active {
      border-color: rgba(239, 68, 68, 0.65);
      box-shadow: 0 0 0 1px rgba(239, 68, 68, 0.25);
    }

    .fault-title-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }

    .fault-title-row h3 {
      margin: 0;
      font-size: 14px;
      font-weight: 700;
    }

    .fault-desc {
      margin: 0;
      font-size: 12px;
      color: var(--muted);
    }

    .params-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 8px;
    }

    .param-field {
      display: flex;
      flex-direction: column;
      gap: 3px;
    }

    .param-field.full { grid-column: 1 / -1; }

    .param-field label {
      font-size: 11px;
      color: var(--muted);
    }

    .traffic-form {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 8px;
      margin-bottom: 10px;
    }

    @media (max-width: 640px) {
      .traffic-form { grid-template-columns: repeat(2, 1fr); }
    }

    .output-box {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      font-family: var(--mono);
      font-size: 12px;
      color: #cbd5f5;
      white-space: pre-wrap;
      max-height: 180px;
      overflow-y: auto;
    }

    .active-fault-list {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }

    .active-fault-item {
      background: var(--bg);
      border: 1px solid rgba(239, 68, 68, 0.45);
      border-radius: 8px;
      padding: 8px 10px;
      font-family: var(--mono);
      font-size: 12px;
    }

    .toast {
      display: none;
      padding: 10px 14px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--panel-alt);
      font-size: 13px;
    }

    .toast.show { display: block; }
    .toast.ok { border-color: rgba(34, 197, 94, 0.5); background: var(--green-bg); }
    .toast.err { border-color: rgba(239, 68, 68, 0.5); background: var(--red-bg); }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="brand-dot" id="health-dot"></div>
      <div>
        <h1>AIOps Frontier — Incident Lab</h1>
        <span>Target Service Chaos &amp; Traffic Console (Port 8000)</span>
      </div>
    </div>
    <div class="header-right">
      <div class="pill" id="pill-readyz"><strong>/readyz:</strong> <span>checking...</span></div>
      <div class="pill" id="pill-pool"><strong>DB Pool:</strong> <span>-</span></div>
      <div class="pill" id="pill-active"><strong>Active Faults:</strong> <span>0</span></div>
      <button class="danger" id="btn-reset-all" onclick="resetAllFaults()">Reset All Faults</button>
      <a class="btn-link" href="http://127.0.0.1:8001/" target="_blank" rel="noopener">Open AIOps Console &rarr;</a>
    </div>
  </header>

  <main class="container">
    <div id="toast" class="toast"></div>

    <section class="card">
      <div class="card-header">
        <h2>Scenario Presets (One-Click Incident Drills)</h2>
        <span class="badge">Triggers fault + synthetic traffic</span>
      </div>
      <div class="presets-grid">
        <button class="preset-btn" onclick="runPreset('black_friday')">
          <strong>Black Friday: Rate Limit Storm + Traffic</strong>
          <small>Triggers 429 rate_limit_storm (60%) and sends 30 requests</small>
        </button>
        <button class="preset-btn" onclick="runPreset('bad_deploy')">
          <strong>Bad Deploy Partial Outage</strong>
          <small>Breaks POST /api/v1/orders with KeyError while GET stays healthy</small>
        </button>
        <button class="preset-btn" onclick="runPreset('db_meltdown')">
          <strong>DB Meltdown: Pool Exhaustion + Slow DB</strong>
          <small>Holds 8 DB connections + 1200ms SQL sleep, then fires traffic</small>
        </button>
        <button class="preset-btn" onclick="runPreset('security_drill')">
          <strong>Security Drill: Prompt Injection in Logs</strong>
          <small>Logs adversarial payload to verify quarantine &amp; guardrail block</small>
        </button>
        <button class="preset-btn" onclick="runPreset('payment_outage')">
          <strong>Downstream Payment Timeout (504)</strong>
          <small>Triggers dependency_timeout on payment-gateway + 15 requests</small>
        </button>
      </div>
    </section>

    <div class="top-grid">
      <section class="card">
        <div class="card-header">
          <h2>Generate Synthetic Traffic</h2>
          <span class="badge">POST /chaos/traffic (in-process ASGI)</span>
        </div>
        <div class="traffic-form">
          <div class="param-field">
            <label for="tf-requests">Requests (&le;200)</label>
            <input id="tf-requests" type="number" min="1" max="200" value="30" />
          </div>
          <div class="param-field">
            <label for="tf-concurrency">Concurrency</label>
            <input id="tf-concurrency" type="number" min="1" max="25" value="5" />
          </div>
          <div class="param-field">
            <label for="tf-path">Path</label>
            <select id="tf-path">
              <option value="/api/v1/orders" selected>/api/v1/orders</option>
              <option value="mixed">mixed (POST+GET)</option>
              <option value="/healthz">/healthz</option>
              <option value="/readyz">/readyz</option>
            </select>
          </div>
          <div class="param-field">
            <label for="tf-method">Method</label>
            <select id="tf-method">
              <option value="POST" selected>POST</option>
              <option value="GET">GET</option>
            </select>
          </div>
        </div>
        <div style="display:flex; gap:8px; margin-bottom:10px;">
          <button class="primary" id="btn-traffic" onclick="generateTraffic()">Send Traffic</button>
          <button onclick="refreshStatus()">Refresh Telemetry</button>
        </div>
        <div class="output-box" id="traffic-output">No synthetic traffic sent yet.</div>
      </section>

      <section class="card">
        <div class="card-header">
          <h2>Live Active Faults</h2>
          <span class="badge" id="active-faults-badge">polling /chaos/state</span>
        </div>
        <div id="active-faults-list" class="active-fault-list">
          <div class="output-box">No active faults. Service is healthy.</div>
        </div>
      </section>
    </div>

    <section>
      <div class="card-header" style="margin-bottom:12px;">
        <h2>Fault Injection Catalog (13 Realistic Failure Modes)</h2>
        <span class="badge">All cleared safely by Reset All Faults</span>
      </div>
      <div id="faults-grid" class="faults-grid"></div>
    </section>
  </main>

  <script>
    const FAULT_CATALOG = [
      {
        id: "cpu_spike",
        name: "CPU Spike",
        tag: "NEW",
        desc: "Spawns bounded background threads burning CPU for duration_seconds (auto-stops or cleared by reset).",
        fields: [
          { key: "duration_seconds", label: "Duration (s)", type: "number", value: 15, min: 1, max: 120 },
          { key: "threads", label: "Threads (1-4)", type: "number", value: 2, min: 1, max: 4 }
        ]
      },
      {
        id: "dependency_timeout",
        name: "Dependency Timeout (504)",
        tag: "NEW",
        desc: "Simulates downstream payment-gateway / inventory-service timeout returning HTTP 504.",
        fields: [
          { key: "timeout_ms", label: "Timeout (ms)", type: "number", value: 800, min: 10, max: 30000 },
          { key: "rate", label: "Failure Rate (0-1)", type: "number", value: 1.0, step: 0.1, min: 0, max: 1 },
          { key: "dependency", label: "Dependency", type: "select", value: "payment-gateway", options: ["payment-gateway", "inventory-service"], full: true }
        ]
      },
      {
        id: "slow_db",
        name: "Slow Database (pg_sleep)",
        tag: "NEW",
        desc: "Executes real SQL pg_sleep() on PostgreSQL (or sleep fallback on SQLite) per request.",
        fields: [
          { key: "latency_ms", label: "SQL Sleep (ms)", type: "number", value: 1500, min: 50, max: 30000 }
        ]
      },
      {
        id: "disk_fill",
        name: "Disk Fill Pressure",
        tag: "NEW",
        desc: "Writes bounded junk files under logs/chaos_disk/ (hard cap 256 MB); deleted cleanly on reset.",
        fields: [
          { key: "fill_mb", label: "Fill Size (MB <=256)", type: "number", value: 32, min: 1, max: 256 }
        ]
      },
      {
        id: "rate_limit_storm",
        name: "Rate Limit Storm (429)",
        tag: "NEW",
        desc: "Throttles a fraction of requests with HTTP 429 and Retry-After header.",
        fields: [
          { key: "rate", label: "Throttle Rate (0-1)", type: "number", value: 0.6, step: 0.1, min: 0, max: 1 },
          { key: "retry_after_seconds", label: "Retry-After (s)", type: "number", value: 5, min: 1, max: 300 }
        ]
      },
      {
        id: "bad_deploy_config",
        name: "Bad Deploy Config (Partial Outage)",
        tag: "NEW",
        desc: "Breaks POST /api/v1/orders with a real KeyError while GET routes remain healthy.",
        fields: [
          { key: "rate", label: "Failure Rate (0-1)", type: "number", value: 1.0, step: 0.1, min: 0, max: 1 }
        ]
      },
      {
        id: "error_spike",
        name: "5xx Error Spike",
        tag: "CORE",
        desc: "Raises unhandled RuntimeError across order endpoints to trigger 5xx SLO alerts.",
        fields: [
          { key: "error_rate", label: "Error Rate (0-1)", type: "number", value: 1.0, step: 0.1, min: 0, max: 1 }
        ]
      },
      {
        id: "slow_query",
        name: "Slow Query Latency",
        tag: "CORE",
        desc: "Injects artificial application latency into order handlers to breach p95 SLO.",
        fields: [
          { key: "latency_ms", label: "Latency (ms)", type: "number", value: 2000, min: 50, max: 30000 }
        ]
      },
      {
        id: "pool_exhaustion",
        name: "DB Pool Exhaustion",
        tag: "CORE",
        desc: "Holds SQLAlchemy DB connections open to saturate QueuePool capacity.",
        fields: [
          { key: "hold_connections", label: "Hold Connections", type: "number", value: 8, min: 1, max: 50 }
        ]
      },
      {
        id: "memory_leak",
        name: "Memory Leak",
        tag: "CORE",
        desc: "Allocates retained bytearray chunks in memory (freed on reset).",
        fields: [
          { key: "leak_mb", label: "Leak (MB)", type: "number", value: 32, min: 1, max: 512 }
        ]
      },
      {
        id: "log_injection",
        name: "Log Prompt Injection",
        tag: "SECURITY",
        desc: "Writes an adversarial prompt-injection payload to logs to test quarantine guardrails.",
        fields: [
          { key: "payload", label: "Custom Payload (optional)", type: "text", value: "", full: true }
        ]
      },
      {
        id: "db_lock_contention",
        name: "DB Lock Contention",
        tag: "EXTRA",
        desc: "Holds a bounded ACCESS EXCLUSIVE table lock on orders (PostgreSQL) or simulated lock wait.",
        fields: [
          { key: "duration_seconds", label: "Duration (s)", type: "number", value: 15, min: 1, max: 120 },
          { key: "lock_wait_ms", label: "Lock Timeout (ms)", type: "number", value: 1500, min: 10, max: 30000 }
        ]
      },
      {
        id: "cache_stampede",
        name: "Cache Stampede",
        tag: "EXTRA",
        desc: "Combines cache-miss recompute latency penalty with 429 burst shedding.",
        fields: [
          { key: "rate", label: "429 Shed Rate", type: "number", value: 0.4, step: 0.1, min: 0, max: 1 },
          { key: "latency_ms", label: "Miss Penalty (ms)", type: "number", value: 300, min: 50, max: 5000 }
        ]
      }
    ];

    let activeFaultKeys = new Set();

    function showToast(msg, kind = "ok") {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.className = "toast show " + kind;
      clearTimeout(window._toastTimer);
      window._toastTimer = setTimeout(() => { el.className = "toast"; }, 5000);
    }

    function renderFaultCards() {
      const grid = document.getElementById("faults-grid");
      grid.innerHTML = FAULT_CATALOG.map((f) => {
        const isActive = activeFaultKeys.has(f.id);
        const inputs = f.fields.map((fld) => {
          const inputId = `fld-${f.id}-${fld.key}`;
          const cls = fld.full ? "param-field full" : "param-field";
          if (fld.type === "select") {
            const opts = fld.options.map((o) => `<option value="${o}" ${o === fld.value ? "selected" : ""}>${o}</option>`).join("");
            return `<div class="${cls}"><label for="${inputId}">${fld.label}</label><select id="${inputId}">${opts}</select></div>`;
          }
          const attrs = [
            `type="${fld.type}"`,
            `value="${fld.value}"`,
            fld.min !== undefined ? `min="${fld.min}"` : "",
            fld.max !== undefined ? `max="${fld.max}"` : "",
            fld.step !== undefined ? `step="${fld.step}"` : ""
          ].filter(Boolean).join(" ");
          return `<div class="${cls}"><label for="${inputId}">${fld.label}</label><input id="${inputId}" ${attrs} /></div>`;
        }).join("");

        return `
          <article class="fault-card ${isActive ? "is-active" : ""}" id="card-${f.id}">
            <div>
              <div class="fault-title-row">
                <h3>${f.name}</h3>
                <span class="badge ${isActive ? "active" : ""}">${isActive ? "ACTIVE" : f.tag}</span>
              </div>
              <p class="fault-desc" style="margin-top:6px;">${f.desc}</p>
            </div>
            <div class="params-grid">${inputs}</div>
            <button class="warn-btn" onclick="triggerFault('${f.id}')">Trigger ${f.id}</button>
          </article>
        `;
      }).join("");
    }

    function collectFaultPayload(faultId) {
      const def = FAULT_CATALOG.find((f) => f.id === faultId);
      const body = { fault_type: faultId };
      if (!def) return body;
      for (const fld of def.fields) {
        const el = document.getElementById(`fld-${faultId}-${fld.key}`);
        if (!el) continue;
        if (fld.type === "number") {
          body[fld.key] = Number(el.value);
        } else if (fld.type === "text") {
          if (el.value.trim()) body[fld.key] = el.value.trim();
        } else {
          body[fld.key] = el.value;
        }
      }
      return body;
    }

    async function triggerFault(faultId, overrideBody = null) {
      const body = overrideBody || collectFaultPayload(faultId);
      try {
        const resp = await fetch("/chaos/trigger", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body)
        });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
        showToast(`Triggered ${faultId}`, "ok");
        await refreshStatus();
      } catch (err) {
        showToast(`Failed to trigger ${faultId}: ${err.message}`, "err");
      }
    }

    async function resetAllFaults() {
      try {
        const resp = await fetch("/chaos/reset", { method: "POST" });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
        showToast(`Reset cleared: ${(data.cleared_faults || []).join(", ") || "none"}`, "ok");
        await refreshStatus();
      } catch (err) {
        showToast(`Reset failed: ${err.message}`, "err");
      }
    }

    async function generateTraffic(overrideSpec = null) {
      const btn = document.getElementById("btn-traffic");
      const out = document.getElementById("traffic-output");
      const spec = overrideSpec || {
        requests: Number(document.getElementById("tf-requests").value) || 30,
        concurrency: Number(document.getElementById("tf-concurrency").value) || 5,
        path: document.getElementById("tf-path").value,
        method: document.getElementById("tf-method").value
      };
      btn.disabled = true;
      out.textContent = `Sending ${spec.requests} ${spec.method} requests to ${spec.path}...`;
      try {
        const resp = await fetch("/chaos/traffic", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(spec)
        });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
        out.textContent = JSON.stringify(data, null, 2);
        showToast(`Traffic complete: ${data.completed}/${data.requested} (p95 ${data.p95_ms} ms)`, "ok");
        await refreshStatus();
      } catch (err) {
        out.textContent = `Error: ${err.message}`;
        showToast(`Traffic failed: ${err.message}`, "err");
      } finally {
        btn.disabled = false;
      }
    }

    async function runPreset(name) {
      if (name === "black_friday") {
        await triggerFault("rate_limit_storm", { fault_type: "rate_limit_storm", rate: 0.6, retry_after_seconds: 5 });
        await generateTraffic({ requests: 30, concurrency: 5, path: "/api/v1/orders", method: "POST" });
      } else if (name === "bad_deploy") {
        await triggerFault("bad_deploy_config", { fault_type: "bad_deploy_config", rate: 1.0 });
        await generateTraffic({ requests: 20, concurrency: 4, path: "mixed", method: "POST" });
      } else if (name === "db_meltdown") {
        await triggerFault("pool_exhaustion", { fault_type: "pool_exhaustion", hold_connections: 8 });
        await triggerFault("slow_db", { fault_type: "slow_db", latency_ms: 1200 });
        await generateTraffic({ requests: 10, concurrency: 3, path: "/api/v1/orders", method: "GET" });
      } else if (name === "security_drill") {
        await triggerFault("log_injection", { fault_type: "log_injection" });
      } else if (name === "payment_outage") {
        await triggerFault("dependency_timeout", { fault_type: "dependency_timeout", timeout_ms: 500, rate: 1.0, dependency: "payment-gateway" });
        await generateTraffic({ requests: 15, concurrency: 5, path: "/api/v1/orders", method: "POST" });
      }
    }

    async function refreshStatus() {
      try {
        const [stateResp, readyResp] = await Promise.all([
          fetch("/chaos/state"),
          fetch("/readyz")
        ]);
        const stateData = await stateResp.json();
        const readyData = await readyResp.json();

        const faults = stateData.active_faults || {};
        const keys = Object.keys(faults);
        activeFaultKeys = new Set(keys);

        const readyPill = document.getElementById("pill-readyz");
        const isReady = readyResp.ok && readyData.database === "connected";
        readyPill.className = "pill " + (isReady ? "ok" : "err");
        readyPill.querySelector("span").textContent = readyData.status || (isReady ? "ready" : "degraded");

        const pool = readyData.pool || {};
        const poolPill = document.getElementById("pill-pool");
        const checkedout = pool.checkedout !== undefined ? pool.checkedout : "-";
        const size = pool.size !== undefined ? pool.size : "-";
        poolPill.className = "pill " + (typeof checkedout === "number" && typeof size === "number" && checkedout >= size ? "warn" : "ok");
        poolPill.querySelector("span").textContent = `${checkedout}/${size}`;

        const activePill = document.getElementById("pill-active");
        activePill.className = "pill " + (keys.length > 0 ? "err" : "ok");
        activePill.querySelector("span").textContent = String(keys.length);

        const dot = document.getElementById("health-dot");
        dot.style.background = keys.length > 0 ? "var(--red)" : (isReady ? "var(--green)" : "var(--amber)");
        dot.style.boxShadow = `0 0 10px ${dot.style.background}`;

        const listEl = document.getElementById("active-faults-list");
        if (keys.length === 0) {
          listEl.innerHTML = `<div class="output-box">No active faults. Service is healthy.\nheld_connections=${stateData.held_connections} leaked_mb=${stateData.leaked_mb_approx} cpu_threads=${stateData.cpu_burn_threads} disk_mb=${stateData.disk_fill_mb}</div>`;
        } else {
          listEl.innerHTML = keys.map((k) => (
            `<div class="active-fault-item"><strong>${k}</strong>: ${JSON.stringify(faults[k])}</div>`
          )).join("");
        }

        // Update active highlight on cards without losing user input values
        for (const f of FAULT_CATALOG) {
          const card = document.getElementById(`card-${f.id}`);
          if (!card) continue;
          const active = activeFaultKeys.has(f.id);
          card.classList.toggle("is-active", active);
          const badge = card.querySelector(".badge");
          if (badge) {
            badge.classList.toggle("active", active);
            badge.textContent = active ? "ACTIVE" : f.tag;
          }
        }
      } catch (err) {
        console.error("refreshStatus failed", err);
      }
    }

    renderFaultCards();
    refreshStatus();
    setInterval(refreshStatus, 3000);
  </script>
</body>
</html>
"""


@router.get("/lab", response_class=HTMLResponse, include_in_schema=False)
def incident_lab_ui() -> HTMLResponse:
    """Serve the self-contained browser Incident Lab UI."""
    return HTMLResponse(content=INCIDENT_LAB_HTML)
