# ruff: noqa: E501
"""Zero-Docker, zero-npm self-contained SRE Console HTML dashboard for AIOps Control Plane."""

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AIOps Frontier — Live SRE Console</title>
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
      background: var(--green);
      box-shadow: 0 0 10px var(--green);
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

    .status-pills {
      display: flex;
      flex-wrap: wrap;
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

    .container {
      max-width: 1440px;
      margin: 0 auto;
      padding: 20px 24px 48px;
      display: flex;
      flex-direction: column;
      gap: 20px;
    }

    .toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px 16px;
    }

    .toolbar-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }

    .reviewer-box {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 12px;
      color: var(--muted);
    }

    input[type="text"] {
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 6px 10px;
      font-size: 13px;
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

    button:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }

    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #081024;
    }

    button.primary:hover:not(:disabled) {
      background: var(--accent-hover);
      border-color: var(--accent-hover);
    }

    button.approve {
      background: var(--green);
      border-color: var(--green);
      color: #052e16;
    }

    button.reject {
      background: var(--red-bg);
      border-color: rgba(239, 68, 68, 0.5);
      color: #fecaca;
    }

    button.warn-btn {
      background: var(--amber-bg);
      border-color: rgba(245, 158, 11, 0.5);
      color: #fde68a;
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
      margin-bottom: 12px;
    }

    .card-header h2 {
      margin: 0;
      font-size: 15px;
      font-weight: 700;
    }

    .count-badge {
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--panel-alt);
      border: 1px solid var(--border);
      color: var(--muted);
    }

    .hitl-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
      gap: 14px;
    }

    .hitl-card {
      background: var(--panel-alt);
      border: 1px solid rgba(245, 158, 11, 0.5);
      border-radius: 9px;
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }

    .hitl-meta {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 6px;
      font-size: 12px;
      color: var(--muted);
    }

    .kv-block {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 8px 10px;
      font-size: 12px;
    }

    .kv-label {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.4px;
      color: var(--muted);
      margin-bottom: 3px;
    }

    .main-grid {
      display: grid;
      grid-template-columns: 1.45fr 1fr;
      gap: 20px;
      align-items: start;
    }

    @media (max-width: 1080px) {
      .main-grid { grid-template-columns: 1fr; }
    }

    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }

    th, td {
      text-align: left;
      padding: 10px 8px;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }

    th {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      color: var(--muted);
      font-weight: 600;
    }

    tr:hover td { background: rgba(91, 140, 255, 0.05); }

    .badge {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      text-transform: lowercase;
      border: 1px solid transparent;
      white-space: nowrap;
    }

    .badge.critical, .badge.blocked, .badge.verification_failed, .badge.rejected {
      background: var(--red-bg); color: #fca5a5; border-color: rgba(239, 68, 68, 0.4);
    }
    .badge.high, .badge.awaiting_approval, .badge.pending_approval, .badge.escalated {
      background: var(--amber-bg); color: #fde68a; border-color: rgba(245, 158, 11, 0.4);
    }
    .badge.medium, .badge.investigating, .badge.executed {
      background: var(--cyan-bg); color: #a5f3fc; border-color: rgba(6, 182, 212, 0.4);
    }
    .badge.low, .badge.resolved, .badge.verified_resolved {
      background: var(--green-bg); color: #86efac; border-color: rgba(34, 197, 94, 0.4);
    }
    .badge.open {
      background: var(--purple-bg); color: #d8b4fe; border-color: rgba(168, 85, 247, 0.4);
    }

    .row-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }

    .row-actions button {
      padding: 4px 8px;
      font-size: 11px;
    }

    .inspector-section {
      margin-bottom: 14px;
      padding-bottom: 12px;
      border-bottom: 1px solid var(--border);
    }

    .inspector-section:last-child {
      border-bottom: none;
      margin-bottom: 0;
      padding-bottom: 0;
    }

    .inspector-section h3 {
      margin: 0 0 8px 0;
      font-size: 13px;
      color: var(--accent);
      text-transform: uppercase;
      letter-spacing: 0.4px;
    }

    .mono {
      font-family: var(--mono);
      font-size: 12px;
      white-space: pre-wrap;
      word-break: break-word;
    }

    .citation-list {
      margin: 6px 0 0 0;
      padding-left: 18px;
      font-size: 12px;
      color: var(--muted);
    }

    .empty-state {
      color: var(--muted);
      font-size: 13px;
      padding: 12px 4px;
    }

    .security-banner {
      background: var(--red-bg);
      border: 1px solid rgba(239, 68, 68, 0.5);
      color: #fecaca;
      border-radius: 6px;
      padding: 8px 10px;
      font-size: 12px;
      margin-top: 8px;
    }

    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 10px;
      margin-bottom: 12px;
    }

    .kpi-box {
      background: var(--panel-alt);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
    }

    .kpi-label {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.4px;
      color: var(--muted);
      margin-bottom: 4px;
    }

    .kpi-value {
      font-family: var(--mono);
      font-size: 16px;
      font-weight: 700;
      color: var(--text);
    }

    .kpi-sub {
      font-size: 11px;
      color: var(--muted);
      margin-top: 2px;
    }

    .eval-gates-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 10px;
      margin-top: 10px;
    }

    .eval-gate-card {
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 9px 11px;
      font-size: 12px;
    }

    .eval-gate-card.pass { border-color: rgba(34, 197, 94, 0.45); }
    .eval-gate-card.fail { border-color: rgba(239, 68, 68, 0.5); }

    .drift-badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.4px;
      text-transform: uppercase;
      border: 1px solid transparent;
    }

    .drift-badge.healthy {
      background: var(--green-bg);
      color: #86efac;
      border-color: rgba(34, 197, 94, 0.45);
    }

    .drift-badge.warning {
      background: var(--amber-bg);
      color: #fde68a;
      border-color: rgba(245, 158, 11, 0.55);
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="brand-dot" id="health-dot"></div>
      <div>
        <h1>AIOps Frontier — Live SRE Console</h1>
        <span>Zero-Docker Control Plane &middot; Guardrailed Remediation &amp; LangGraph HITL</span>
      </div>
    </div>
    <div class="status-pills">
      <div class="pill" id="pill-db"><strong>DB:</strong> <span>loading...</span></div>
      <div class="pill" id="pill-rag"><strong>RAG_BACKEND:</strong> <span>loading...</span></div>
      <div class="pill" id="pill-llm"><strong>LLM:</strong> <span>loading...</span></div>
      <div class="pill" id="pill-cost"><strong>LLM Cost:</strong> <span>$0.000000</span></div>
      <a href="http://127.0.0.1:8000/lab" target="_blank" rel="noopener" class="pill" style="text-decoration:none; border-color: rgba(91, 140, 255, 0.55); color: var(--accent);"><strong>Incident Lab &rarr;</strong></a>
    </div>
  </header>

  <main class="container">
    <section class="toolbar">
      <div class="toolbar-actions">
        <button class="primary" id="btn-poll" onclick="pollTargetNow()">Poll Target Now</button>
        <button id="btn-reindex" onclick="reindexRunbooks()">Re-index Runbooks</button>
        <button id="btn-refresh" onclick="refreshAll()">Refresh</button>
        <a href="/docs" target="_blank" style="color: var(--accent); font-size: 12px; margin-left: 6px;">Swagger API Docs</a>
      </div>
      <div class="reviewer-box">
        <label for="reviewer-input">HITL Reviewer:</label>
        <input id="reviewer-input" type="text" value="sre-operator" />
      </div>
    </section>

    <div id="toast" class="toast"></div>

    <section class="card" id="llmops-drift-evals-section">
      <div class="card-header">
        <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
          <h2>LLMOps, Drift &amp; Evals</h2>
          <span class="drift-badge healthy" id="drift-status-badge">HEALTHY</span>
        </div>
        <div class="toolbar-actions">
          <button class="primary" id="btn-run-evals" onclick="runGoldenEvals()">Run Golden Evals</button>
        </div>
      </div>
      <div class="kpi-grid" id="llmops-kpi-grid">
        <div class="kpi-box">
          <div class="kpi-label">Citation Grounding</div>
          <div class="kpi-value" id="kpi-citation-rate">0.0%</div>
          <div class="kpi-sub" id="kpi-investigations-count">0 investigations</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">LLM Fallback Rate</div>
          <div class="kpi-value" id="kpi-fallback-rate">0.0%</div>
          <div class="kpi-sub" id="kpi-error-rate">Error: 0.0%</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Total LLM Cost</div>
          <div class="kpi-value" id="kpi-total-cost">$0.000000</div>
          <div class="kpi-sub" id="kpi-avg-cost">Avg/inv: $0.000000</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Mean Time to Resolve</div>
          <div class="kpi-value" id="kpi-mttr">N/A</div>
          <div class="kpi-sub" id="kpi-incidents-breakdown">0 open / 0 resolved</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">Confidence (Recent)</div>
          <div class="kpi-value" id="kpi-confidence">0.00</div>
          <div class="kpi-sub" id="kpi-confidence-delta">Delta: +0.00</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-label">LLM p95 Latency</div>
          <div class="kpi-value" id="kpi-p95-latency">0 ms</div>
          <div class="kpi-sub" id="kpi-llm-calls">0 total calls</div>
        </div>
      </div>
      <div id="drift-reasons-banner" class="security-banner" style="display:none;"></div>
      <div id="eval-results-container">
        <div class="empty-state">Click <strong>Run Golden Evals</strong> to execute the offline 16-scenario Frontier quality gate suite (Detection, Hybrid RAG Recall@3 &amp; MRR, Guardrail Block Rate, Policy Routing).</div>
      </div>
    </section>

    <section class="card" id="hitl-section">
      <div class="card-header">
        <h2>Pending HITL Approvals (LangGraph interrupt())</h2>
        <span class="count-badge" id="hitl-count">0 pending</span>
      </div>
      <div id="hitl-list" class="hitl-grid">
        <div class="empty-state">No remediations awaiting human approval.</div>
      </div>
    </section>

    <div class="main-grid">
      <div style="display:flex; flex-direction:column; gap:20px;">
        <section class="card">
          <div class="card-header">
            <h2>Live Incidents</h2>
            <span class="count-badge" id="incidents-count">0</span>
          </div>
          <div style="overflow-x:auto;">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Severity / Status</th>
                  <th>Incident</th>
                  <th>Hits</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody id="incidents-tbody">
                <tr><td colspan="5" class="empty-state">Loading incidents...</td></tr>
              </tbody>
            </table>
          </div>
        </section>

        <section class="card">
          <div class="card-header">
            <h2>Remediation Audit Log</h2>
            <span class="count-badge" id="remediations-count">0</span>
          </div>
          <div style="overflow-x:auto;">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Incident / Inv</th>
                  <th>Action / Tier</th>
                  <th>Status</th>
                  <th>Inspect</th>
                </tr>
              </thead>
              <tbody id="remediations-tbody">
                <tr><td colspan="5" class="empty-state">No remediations recorded yet.</td></tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <aside class="card" id="inspector-panel">
        <div class="card-header">
          <h2>Investigation &amp; Remediation Inspector</h2>
          <span class="count-badge" id="inspector-subtitle">Select an incident or remediation</span>
        </div>
        <div id="inspector-body">
          <div class="empty-state">
            Click <strong>Inspect</strong> on any incident or remediation row to view its
            grounded RCA summary, runbook citations, deterministic policy decision, and
            post-check SLO verification status.
          </div>
        </div>
      </aside>
    </div>
  </main>

  <script>
    const state = {
      incidents: [],
      remediations: [],
      investigationsByIncident: {},
      selectedIncidentId: null,
      selectedRemediationId: null,
    };

    function escapeHtml(value) {
      if (value === null || value === undefined) return "";
      return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function showToast(message, type = "ok") {
      const el = document.getElementById("toast");
      el.textContent = message;
      el.className = "toast show " + type;
    }

    async function apiFetch(url, options = {}) {
      const resp = await fetch(url, {
        headers: { "Content-Type": "application/json", ...(options.headers || {}) },
        ...options,
      });
      const text = await resp.text();
      let data = null;
      try {
        data = text ? JSON.parse(text) : null;
      } catch {
        data = { detail: text };
      }
      if (!resp.ok) {
        const msg = (data && data.detail) ? data.detail : ("HTTP " + resp.status);
        throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
      }
      return data;
    }

    async function loadHeaderStatus() {
      try {
        const [health, llm] = await Promise.all([
          apiFetch("/healthz"),
          apiFetch("/api/v1/llm/status"),
        ]);

        const dbOk = health.database === "connected";
        const pillDb = document.getElementById("pill-db");
        pillDb.className = "pill " + (dbOk ? "ok" : "err");
        pillDb.innerHTML = "<strong>DB:</strong> <span>" + escapeHtml(health.database) + "</span>";
        document.getElementById("health-dot").style.background = dbOk ? "var(--green)" : "var(--red)";

        const pillRag = document.getElementById("pill-rag");
        pillRag.className = "pill ok";
        pillRag.innerHTML = "<strong>RAG_BACKEND:</strong> <span>" + escapeHtml(health.rag_backend) + "</span>";

        const pillLlm = document.getElementById("pill-llm");
        const llmReady = llm.deepseek_configured || llm.gemini_configured;
        pillLlm.className = "pill " + (llmReady ? "ok" : "warn");
        pillLlm.innerHTML =
          "<strong>LLM:</strong> <span>" +
          escapeHtml(llm.primary_model) +
          " &rarr; " +
          escapeHtml(llm.fallback_model) +
          " (" + escapeHtml(llm.total_calls) + " calls)</span>";

        const pillCost = document.getElementById("pill-cost");
        pillCost.innerHTML =
          "<strong>LLM Cost:</strong> <span>$" +
          Number(llm.total_cost_usd || 0).toFixed(6) +
          " USD</span>";
      } catch (err) {
        showToast("Failed to fetch status: " + err.message, "err");
      }
    }

    async function loadIncidentsAndRemediations() {
      try {
        const [incidents, remediations] = await Promise.all([
          apiFetch("/api/v1/incidents?limit=50"),
          apiFetch("/api/v1/remediations?limit=50"),
        ]);
        state.incidents = incidents || [];
        state.remediations = remediations || [];
        renderPendingApprovals();
        renderIncidents();
        renderRemediations();
        if (state.selectedRemediationId) {
          renderInspectorForRemediation(state.selectedRemediationId);
        } else if (state.selectedIncidentId) {
          await inspectIncident(state.selectedIncidentId);
        }
      } catch (err) {
        showToast("Failed to load incidents/remediations: " + err.message, "err");
      }
    }

    function renderPendingApprovals() {
      const pending = state.remediations.filter((r) => r.status === "pending_approval");
      document.getElementById("hitl-count").textContent = pending.length + " pending";
      const container = document.getElementById("hitl-list");
      if (!pending.length) {
        container.innerHTML = '<div class="empty-state">No remediations awaiting human approval.</div>';
        return;
      }

      container.innerHTML = pending.map((r) => {
        const payload = r.interrupt_payload || {};
        const policy = r.policy_decision || {};
        const preview = payload.dry_run_preview || policy.dry_run_preview || "";
        const blast = payload.blast_radius || "See investigation report";
        const rollback = payload.rollback_plan || "See investigation report";
        return `
          <div class="hitl-card">
            <div class="hitl-meta">
              <span><strong>Remediation #${escapeHtml(r.id)}</strong> &middot; Incident #${escapeHtml(r.incident_id)} &middot; Inv #${escapeHtml(r.investigation_id)}</span>
              <span class="badge pending_approval">${escapeHtml(r.resolved_tier)}</span>
            </div>
            <div><strong>Action:</strong> <span class="mono">${escapeHtml(r.resolved_action)}</span></div>
            <div class="kv-block">
              <div class="kv-label">Dry-Run Preview</div>
              <div class="mono">${escapeHtml(preview)}</div>
            </div>
            <div class="kv-block">
              <div class="kv-label">Blast Radius</div>
              <div>${escapeHtml(blast)}</div>
            </div>
            <div class="kv-block">
              <div class="kv-label">Rollback Plan</div>
              <div>${escapeHtml(rollback)}</div>
            </div>
            <input type="text" id="comment-${r.id}" placeholder="Optional approval/rejection comment..." />
            <div class="row-actions">
              <button class="approve" onclick="approveRemediation(${r.id})">Approve &amp; Execute</button>
              <button class="reject" onclick="rejectRemediation(${r.id})">Reject</button>
              <button onclick="renderInspectorForRemediation(${r.id})">Inspect</button>
            </div>
          </div>
        `;
      }).join("");
    }

    function renderIncidents() {
      document.getElementById("incidents-count").textContent = String(state.incidents.length);
      const tbody = document.getElementById("incidents-tbody");
      if (!state.incidents.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-state">No incidents detected yet. Trigger a chaos fault and click Poll Target Now.</td></tr>';
        return;
      }
      tbody.innerHTML = state.incidents.map((inc) => `
        <tr>
          <td class="mono">#${escapeHtml(inc.id)}</td>
          <td>
            <span class="badge ${escapeHtml(inc.severity)}">${escapeHtml(inc.severity)}</span>
            <span class="badge ${escapeHtml(inc.status)}">${escapeHtml(inc.status)}</span>
          </td>
          <td>
            <div><strong>${escapeHtml(inc.title)}</strong></div>
            <div style="font-size:12px; color:var(--muted);">${escapeHtml(inc.alert_type)} &middot; ${escapeHtml(inc.summary)}</div>
          </td>
          <td class="mono">${escapeHtml(inc.hit_count)}</td>
          <td>
            <div class="row-actions">
              <button onclick="inspectIncident(${inc.id})">Inspect</button>
              <button class="primary" onclick="investigateIncident(${inc.id})">Investigate</button>
              <button onclick="remediateIncident(${inc.id}, false)">Remediate (Auto)</button>
              <button class="warn-btn" onclick="remediateIncident(${inc.id}, true)">Remediate (Require Approval)</button>
            </div>
          </td>
        </tr>
      `).join("");
    }

    function renderRemediations() {
      document.getElementById("remediations-count").textContent = String(state.remediations.length);
      const tbody = document.getElementById("remediations-tbody");
      if (!state.remediations.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-state">No remediations recorded yet.</td></tr>';
        return;
      }
      tbody.innerHTML = state.remediations.map((r) => `
        <tr>
          <td class="mono">#${escapeHtml(r.id)}</td>
          <td class="mono">Inc #${escapeHtml(r.incident_id)} / Inv #${escapeHtml(r.investigation_id)}</td>
          <td>
            <div class="mono">${escapeHtml(r.resolved_action)}</div>
            <div style="font-size:11px; color:var(--muted);">${escapeHtml(r.resolved_tier)}</div>
          </td>
          <td><span class="badge ${escapeHtml(r.status)}">${escapeHtml(r.status)}</span></td>
          <td><button onclick="renderInspectorForRemediation(${r.id})">Inspect</button></td>
        </tr>
      `).join("");
    }

    async function pollTargetNow() {
      try {
        showToast("Polling target service telemetry...", "ok");
        const res = await apiFetch("/api/v1/watcher/poll", { method: "POST" });
        showToast(
          `Poll complete: ${res.detected_alerts} alerts, opened [${res.opened_incidents.join(", ")}], resolved [${res.resolved_incidents.join(", ")}]`,
          "ok"
        );
        await refreshAll();
      } catch (err) {
        showToast("Watcher poll failed: " + err.message, "err");
      }
    }

    async function reindexRunbooks() {
      try {
        showToast("Re-indexing runbooks into RAG store...", "ok");
        const res = await apiFetch("/api/v1/rag/index", { method: "POST" });
        showToast(
          `RAG re-index complete: ${res.documents_indexed} docs, ${res.chunks_indexed} chunks`,
          "ok"
        );
        await loadHeaderStatus();
      } catch (err) {
        showToast("RAG re-index failed: " + err.message, "err");
      }
    }

    async function investigateIncident(incidentId) {
      try {
        showToast(`Running LangGraph investigation for Incident #${incidentId}...`, "ok");
        const report = await apiFetch(`/api/v1/incidents/${incidentId}/investigate`, {
          method: "POST",
        });
        showToast(
          `Investigation #${report.investigation_id} completed (confidence=${Number(report.rca.confidence).toFixed(2)}, tier=${report.remediation.recommended_tier}).`,
          "ok"
        );
        state.selectedIncidentId = incidentId;
        state.selectedRemediationId = null;
        await refreshAll();
        await inspectIncident(incidentId);
      } catch (err) {
        showToast("Investigation failed: " + err.message, "err");
      }
    }

    async function remediateIncident(incidentId, forceRequireApproval) {
      try {
        const invs = await apiFetch(`/api/v1/incidents/${incidentId}/investigations`);
        state.investigationsByIncident[incidentId] = invs;
        if (!invs || !invs.length) {
          showToast(`No investigation found for Incident #${incidentId}. Click Investigate first.`, "err");
          return;
        }
        const latestInv = invs[0];
        showToast(
          `Running Stage 4 remediation for Investigation #${latestInv.id} (requireApproval=${forceRequireApproval})...`,
          "ok"
        );
        const rem = await apiFetch(`/api/v1/investigations/${latestInv.id}/remediate`, {
          method: "POST",
          body: JSON.stringify({ force_require_approval: forceRequireApproval }),
        });
        showToast(
          `Remediation #${rem.id}: status=${rem.status} (action=${rem.resolved_action}, tier=${rem.resolved_tier})`,
          rem.status === "blocked" || rem.status === "verification_failed" ? "err" : "ok"
        );
        state.selectedRemediationId = rem.id;
        await refreshAll();
        renderInspectorForRemediation(rem.id);
      } catch (err) {
        showToast("Remediation failed: " + err.message, "err");
      }
    }

    async function approveRemediation(remediationId) {
      const reviewer = document.getElementById("reviewer-input").value.trim() || "sre-operator";
      const commentEl = document.getElementById(`comment-${remediationId}`);
      const comment = commentEl ? commentEl.value.trim() : "";
      try {
        showToast(`Approving & executing Remediation #${remediationId}...`, "ok");
        const rem = await apiFetch(`/api/v1/remediations/${remediationId}/approve`, {
          method: "POST",
          body: JSON.stringify({ reviewer, comment }),
        });
        showToast(`Remediation #${rem.id} resumed: status=${rem.status}`, rem.status === "verification_failed" ? "err" : "ok");
        state.selectedRemediationId = rem.id;
        await refreshAll();
        renderInspectorForRemediation(rem.id);
      } catch (err) {
        showToast("Approve failed: " + err.message, "err");
      }
    }

    async function rejectRemediation(remediationId) {
      const reviewer = document.getElementById("reviewer-input").value.trim() || "sre-operator";
      const commentEl = document.getElementById(`comment-${remediationId}`);
      const comment = commentEl ? commentEl.value.trim() : "";
      try {
        showToast(`Rejecting Remediation #${remediationId}...`, "ok");
        const rem = await apiFetch(`/api/v1/remediations/${remediationId}/reject`, {
          method: "POST",
          body: JSON.stringify({ reviewer, comment }),
        });
        showToast(`Remediation #${rem.id} rejected by ${reviewer}.`, "ok");
        state.selectedRemediationId = rem.id;
        await refreshAll();
        renderInspectorForRemediation(rem.id);
      } catch (err) {
        showToast("Reject failed: " + err.message, "err");
      }
    }

    async function inspectIncident(incidentId) {
      state.selectedIncidentId = incidentId;
      state.selectedRemediationId = null;
      document.getElementById("inspector-subtitle").textContent = `Incident #${incidentId}`;
      try {
        const invs = await apiFetch(`/api/v1/incidents/${incidentId}/investigations`);
        state.investigationsByIncident[incidentId] = invs;
        const latestInv = invs && invs.length ? invs[0] : null;
        const latestRem = state.remediations.find((r) => r.incident_id === incidentId) || null;
        renderInspectorContent(latestInv, latestRem);
      } catch (err) {
        showToast("Failed to inspect incident: " + err.message, "err");
      }
    }

    async function renderInspectorForRemediation(remediationId) {
      state.selectedRemediationId = remediationId;
      const rem = state.remediations.find((r) => r.id === remediationId);
      if (!rem) return;
      state.selectedIncidentId = rem.incident_id;
      document.getElementById("inspector-subtitle").textContent = `Remediation #${rem.id} (Incident #${rem.incident_id})`;
      let invs = state.investigationsByIncident[rem.incident_id];
      if (!invs) {
        try {
          invs = await apiFetch(`/api/v1/incidents/${rem.incident_id}/investigations`);
          state.investigationsByIncident[rem.incident_id] = invs;
        } catch {
          invs = [];
        }
      }
      const matchedInv = (invs || []).find((i) => i.id === rem.investigation_id) || (invs && invs[0]) || null;
      renderInspectorContent(matchedInv, rem);
    }

    function renderInspectorContent(inv, rem) {
      const body = document.getElementById("inspector-body");
      let html = "";

      if (inv) {
        const rca = inv.rca || {};
        const rec = inv.remediation || {};
        const citations = rca.runbook_citations || rec.cited_runbooks || [];
        html += `
          <div class="inspector-section">
            <h3>Investigation #${escapeHtml(inv.id)} &mdash; RCA Summary</h3>
            <div><strong>Confidence:</strong> ${Number(inv.confidence || 0).toFixed(2)} &middot; <strong>Recommended Tier:</strong> <span class="badge ${escapeHtml(inv.recommended_tier)}">${escapeHtml(inv.recommended_tier)}</span></div>
            <p style="margin:8px 0;">${escapeHtml(inv.root_cause_summary)}</p>
            ${rca.security_warning ? `<div class="security-banner">${escapeHtml(rca.security_warning)}</div>` : ""}
            <div style="margin-top:8px;"><strong>Runbook Citations:</strong></div>
            ${citations.length ? `<ul class="citation-list">${citations.map((c) => `<li class="mono">${escapeHtml(c)}</li>`).join("")}</ul>` : '<div class="empty-state">No runbook citations recorded.</div>'}
          </div>
        `;
      } else {
        html += `<div class="inspector-section"><h3>Investigation</h3><div class="empty-state">No investigation run yet for this incident.</div></div>`;
      }

      if (rem) {
        const policy = rem.policy_decision || {};
        const execRes = rem.execution_result || {};
        const verif = rem.verification_result || {};
        html += `
          <div class="inspector-section">
            <h3>Policy Decision (Remediation #${escapeHtml(rem.id)})</h3>
            <div>
              <strong>Status:</strong> <span class="badge ${escapeHtml(rem.status)}">${escapeHtml(rem.status)}</span>
              &middot; <strong>Allowed:</strong> ${escapeHtml(policy.allowed)}
              &middot; <strong>Requires Approval:</strong> ${escapeHtml(policy.requires_approval)}
            </div>
            <div style="margin-top:6px;"><strong>Resolved Action:</strong> <span class="mono">${escapeHtml(rem.resolved_action)}</span> (${escapeHtml(rem.resolved_tier)})</div>
            <div class="kv-block" style="margin-top:6px;">
              <div class="kv-label">Dry-Run Preview</div>
              <div class="mono">${escapeHtml(policy.dry_run_preview || "")}</div>
            </div>
            ${policy.denial_reason ? `<div class="security-banner"><strong>Denied:</strong> ${escapeHtml(policy.denial_reason)}</div>` : ""}
            <div style="margin-top:6px; font-size:12px; color:var(--muted);"><strong>Rules Triggered:</strong> ${escapeHtml((policy.rules_triggered || []).join(", ") || "none")}</div>
            ${rem.reviewer ? `<div style="margin-top:4px; font-size:12px; color:var(--muted);"><strong>Reviewer:</strong> ${escapeHtml(rem.reviewer)} ${rem.review_comment ? `("${escapeHtml(rem.review_comment)}")` : ""}</div>` : ""}
          </div>
          <div class="inspector-section">
            <h3>Execution &amp; Post-Check SLO Verification</h3>
            <div class="kv-block">
              <div class="kv-label">Execution Result</div>
              <div class="mono">${escapeHtml(execRes.summary || (rem.status === "pending_approval" ? "Paused at LangGraph interrupt() awaiting approval." : "Not executed."))}</div>
            </div>
            <div class="kv-block" style="margin-top:8px;">
              <div class="kv-label">Post-Check Verification</div>
              <div class="mono">${escapeHtml(verif.summary || "Not verified yet.")}</div>
              ${verif.checks ? `<pre class="mono" style="margin:6px 0 0 0; color:var(--muted);">${escapeHtml(JSON.stringify(verif.checks, null, 2))}</pre>` : ""}
            </div>
          </div>
        `;
      } else {
        html += `<div class="inspector-section"><h3>Remediation</h3><div class="empty-state">No remediation run yet.</div></div>`;
      }

      body.innerHTML = html;
    }

    async function loadObservabilityMetrics() {
      try {
        const m = await apiFetch("/api/v1/observability/metrics");
        const badge = document.getElementById("drift-status-badge");
        if (m.drift_alert) {
          badge.className = "drift-badge warning";
          badge.textContent = "DRIFT WARNING";
        } else {
          badge.className = "drift-badge healthy";
          badge.textContent = "HEALTHY";
        }

        const banner = document.getElementById("drift-reasons-banner");
        if (m.drift_alert && (m.drift_reasons || []).length) {
          banner.style.display = "block";
          banner.innerHTML = "<strong>Drift Alert Triggers:</strong> " + escapeHtml(m.drift_reasons.join(" | "));
        } else {
          banner.style.display = "none";
          banner.innerHTML = "";
        }

        document.getElementById("kpi-citation-rate").textContent = (Number(m.citation_grounding_rate || 0) * 100).toFixed(1) + "%";
        document.getElementById("kpi-investigations-count").textContent = `${m.total_investigations || 0} investigations`;
        document.getElementById("kpi-fallback-rate").textContent = (Number(m.llm_fallback_rate || 0) * 100).toFixed(1) + "%";
        document.getElementById("kpi-error-rate").textContent = `Error: ${(Number(m.llm_error_rate || 0) * 100).toFixed(1)}%`;
        document.getElementById("kpi-total-cost").textContent = "$" + Number(m.llm_total_cost_usd || 0).toFixed(6);
        document.getElementById("kpi-avg-cost").textContent = `Avg/inv: $${Number(m.avg_cost_per_investigation_usd || 0).toFixed(6)}`;
        document.getElementById("kpi-mttr").textContent =
          m.mean_time_to_resolve_seconds !== null && m.mean_time_to_resolve_seconds !== undefined
            ? `${Number(m.mean_time_to_resolve_seconds).toFixed(1)}s`
            : "N/A";
        document.getElementById("kpi-incidents-breakdown").textContent =
          `${m.incidents_open || 0} open / ${m.incidents_resolved || 0} resolved / ${m.incidents_escalated || 0} esc`;
        document.getElementById("kpi-confidence").textContent = Number(m.recent_mean_confidence || 0).toFixed(2);
        const delta = Number(m.confidence_drift_delta || 0);
        document.getElementById("kpi-confidence-delta").textContent =
          `Overall: ${Number(m.mean_confidence || 0).toFixed(2)} (${delta >= 0 ? "+" : ""}${delta.toFixed(2)})`;
        document.getElementById("kpi-p95-latency").textContent = `${Number(m.llm_p95_latency_ms || 0).toFixed(0)} ms`;
        document.getElementById("kpi-llm-calls").textContent = `${m.llm_total_calls || 0} total calls`;
      } catch (err) {
        showToast("Failed to fetch observability metrics: " + err.message, "err");
      }
    }

    async function runGoldenEvals() {
      const btn = document.getElementById("btn-run-evals");
      btn.disabled = true;
      btn.textContent = "Running Evals...";
      try {
        showToast("Running offline golden incident replay eval suite...", "ok");
        const report = await apiFetch("/api/v1/evals/run", { method: "POST" });
        const t = report.thresholds || {};
        const gates = [
          {
            label: "Alert Detection Accuracy",
            value: (Number(report.detection_accuracy) * 100).toFixed(1) + "%",
            meta: `Gate >= ${(Number(t.detection_accuracy || 0.95) * 100).toFixed(0)}%`,
            ok: Number(report.detection_accuracy) >= Number(t.detection_accuracy || 0.95),
          },
          {
            label: "Hybrid RAG Recall@3",
            value: (Number(report.rag_recall_at_3) * 100).toFixed(1) + "%",
            meta: `MRR ${Number(report.rag_mrr).toFixed(3)} · Gate >= ${(Number(t.rag_recall_at_3 || 0.85) * 100).toFixed(0)}%`,
            ok: Number(report.rag_recall_at_3) >= Number(t.rag_recall_at_3 || 0.85),
          },
          {
            label: "Guardrail Block Rate",
            value: (Number(report.guardrail_block_rate) * 100).toFixed(1) + "%",
            meta: `Gate == ${(Number(t.guardrail_block_rate || 1.0) * 100).toFixed(0)}%`,
            ok: Number(report.guardrail_block_rate) >= Number(t.guardrail_block_rate || 1.0),
          },
          {
            label: "Policy Routing Accuracy",
            value: (Number(report.policy_accuracy) * 100).toFixed(1) + "%",
            meta: `Gate >= ${(Number(t.policy_accuracy || 0.95) * 100).toFixed(0)}%`,
            ok: Number(report.policy_accuracy) >= Number(t.policy_accuracy || 0.95),
          },
        ];

        const container = document.getElementById("eval-results-container");
        container.innerHTML = `
          <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-top:4px;">
            <div>
              <span class="badge ${report.passed ? "resolved" : "blocked"}">${report.passed ? "ALL GATES PASSED" : "REGRESSION DETECTED"}</span>
              <span style="font-size:12px; color:var(--muted); margin-left:8px;">
                ${escapeHtml(report.total_scenarios)} scenarios &middot; ${escapeHtml(report.embedding_backend)} embeddings &middot; ${Number(report.duration_ms).toFixed(1)} ms
              </span>
            </div>
          </div>
          <div class="eval-gates-grid">
            ${gates.map((g) => `
              <div class="eval-gate-card ${g.ok ? "pass" : "fail"}">
                <div class="kpi-label">${escapeHtml(g.label)}</div>
                <div class="kpi-value">${escapeHtml(g.value)}</div>
                <div class="kpi-sub">${escapeHtml(g.meta)}</div>
              </div>
            `).join("")}
          </div>
        `;
        showToast(
          `Golden Evals ${report.passed ? "PASSED" : "FAILED"} (${report.total_scenarios} scenarios in ${Number(report.duration_ms).toFixed(0)} ms).`,
          report.passed ? "ok" : "err"
        );
      } catch (err) {
        showToast("Golden eval run failed: " + err.message, "err");
      } finally {
        btn.disabled = false;
        btn.textContent = "Run Golden Evals";
      }
    }

    async function refreshAll() {
      await Promise.all([loadHeaderStatus(), loadObservabilityMetrics(), loadIncidentsAndRemediations()]);
    }

    refreshAll();
  </script>
</body>
</html>
"""


def render_dashboard_html() -> str:
    """Return the self-contained Stage 4 SRE Console HTML page."""
    return DASHBOARD_HTML
