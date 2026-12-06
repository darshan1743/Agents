# AIOps Frontier — Zero-Docker Autonomous Incident Triage & Remediation

A production-grade Python AIOps platform designed to run **100% locally with zero Docker containers**, backed only by **Python 3.13 + local PostgreSQL 18**.

---

## Architecture (Zero-Docker Native Stack)

* **Local PostgreSQL 18 (`brew services`):** Single persistence layer for target app data, incident state, hybrid RAG chunks/embeddings, and LLM usage audit logs.
* **Target Service (`:8000` — `app/main.py`):** Production-style FastAPI service with SQLAlchemy connection pooling, native Prometheus `/metrics`, structured JSON logs (`logs/app.jsonl`), and a chaos fault-injection engine.
* **AIOps Control Plane (`:8001` — `aiops/api.py`):**
  * **Hybrid RAG (`aiops/rag/`):** Section-aware Markdown chunker, zero-cost local `fastembed` ONNX embeddings (`BAAI/bge-small-en-v1.5`), pluggable vector backend (**local PostgreSQL** default or **Pinecone free-tier serverless**), BM25 lexical ranking, and Reciprocal Rank Fusion (RRF) with strict chunk-ID citations.
  * **Native Alert Watcher (`aiops/watcher/`):** Polls `/readyz`, `/metrics`, and `logs/app.jsonl` without Docker Prometheus/Alertmanager/Loki, deduplicating alerts into Postgres `incidents` and auto-resolving cleared faults.
  * **Multi-Model LLM Gateway (`aiops/llm/`):** `LiteLLM` router configured for **DeepSeek API** primary (`deepseek/deepseek-chat` & `deepseek/deepseek-reasoner`) with automatic **Gemini API** (`gemini/gemini-2.5-flash`) fallback and Postgres cost/token logging.
  * **Read-Only Diagnostic Tools (`aiops/tools/`):** Strictly read-only target health (`/readyz`, `/chaos/state`), Prometheus `/metrics`, recent git history, Hybrid RAG runbook lookup, and a deterministic log sanitizer that redacts adversarial prompt-injection payloads before any LLM call.
  * **LangGraph Multi-Agent Investigation Pipeline (`aiops/agents/`):** 4-node `StateGraph` (`router_node` → `investigator_node` → `rag_researcher_node` → `rca_planner_node`) with `MemorySaver` checkpointing, strict Pydantic v2 structured outputs, runbook-grounded RCA & tiered remediation plans, security guardrails, and Postgres `incident_investigations` persistence.
  * **Deterministic Policy Guardrails (`aiops/guardrails/`):** Fail-closed allowlist engine (`PolicyEngine`) that hard-blocks destructive commands (`DROP TABLE`, `drop_database`, `delete_database`, `rm -rf`, `truncate`, `force-push`, `shutdown -h`), blocks auto-remediation on prompt-injection incidents (forcing `security_quarantine` escalation), and gates Tier 1 auto-fix vs. Tier 2 HITL approval.
  * **Safe Remediation, LangGraph `interrupt()` HITL & Post-Check SLO Verifier (`aiops/remediation/`):** Compiled LangGraph remediation workflow using `langgraph.types.interrupt()` + `Command(resume=...)` with Postgres `remediation_actions` audit persistence (including restart-durable approval fallback), allowlisted `ActionExecutor`, and `/readyz` + `/metrics` SLO recovery verification (`PostCheckVerifier`).
  * **Live Native SRE Console (`aiops/ui.py` at `http://127.0.0.1:8001/`):** Zero-npm, self-contained dark SRE web dashboard showing live DB/RAG/LLM status & cost, **LLMOps, Drift & Evals** panel (live drift badge, citation grounding %, fallback rate, MTTR, and on-demand Golden Eval runner), incidents table, one-click Investigate & Remediate (Auto / Require Approval), Pending HITL Approval cards (`dry_run_preview`, `blast_radius`, `rollback_plan`, Approve / Reject), and an Investigation & Remediation Inspector.
  * **LLMOps, Drift Monitoring & Golden Incident Replay Evals (`aiops/observability/`, `evals/`):** Live Postgres-computed unit economics, confidence drift detection (`GET /api/v1/observability/metrics`), a 16-scenario offline golden incident replay harness (`POST /api/v1/evals/run` & `python -m evals.runner`), and an eval-gated GitHub Actions CI/CD workflow (`.github/workflows/ci.yml`).

---

## Local Setup (macOS + Fresh PostgreSQL)

### 1. Start PostgreSQL and Create the Database
```bash
brew services start postgresql@18
createdb aiops_app
```

### 2. Configure Environment Variables
```bash
cp .env.example .env
# Add your DEEPSEEK_API_KEY (and optional GEMINI_API_KEY from AI Studio) in .env
```

### 3. Install Python Dependencies
```bash
uv sync --python 3.13
```

### 4. Initialize Tables & Index the Runbook Knowledge Base
```bash
# Create Target + AIOps tables in PostgreSQL
.venv/bin/python -m scripts.init_db

# Index seeded Python runbooks & postmortems into the configured Hybrid RAG backend
.venv/bin/python -m aiops.rag.cli index
```

#### Optional: Enable Pinecone Free-Tier Serverless RAG Backend
By default, Hybrid RAG runs 100% locally on PostgreSQL (`RAG_BACKEND=postgres`). To use a managed **Pinecone free-tier serverless** index instead:

1. Create a free API key in the Pinecone console and set these variables in `.env`:
   ```env
   RAG_BACKEND=pinecone
   PINECONE_API_KEY=<your-pinecone-api-key>
   PINECONE_INDEX_NAME=aiops-runbooks
   PINECONE_NAMESPACE=knowledge-base
   PINECONE_CLOUD=aws
   PINECONE_REGION=us-east-1
   PINECONE_DIMENSION=384
   ```
2. Index your runbooks (auto-creates the 384-dim cosine serverless index on first run):
   ```bash
   .venv/bin/python -m aiops.rag.cli index
   ```
3. Verify the active RAG backend at `GET http://127.0.0.1:8001/healthz` (`"rag_backend": "pinecone"`).

### 5. Run Both Services Locally (No Docker)
Start both services with a single command:
```bash
.venv/bin/python -m scripts.dev
```

Or run them in separate terminals:
```bash
# Terminal 1 — Target FastAPI Service
.venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — AIOps Control Plane (Alert Watcher + Hybrid RAG + LLM Gateway)
.venv/bin/uvicorn aiops.api:app --reload --host 127.0.0.1 --port 8001
```

* Live Native SRE Dashboard: `http://127.0.0.1:8001/`
* **Browser Incident Lab UI:** `http://127.0.0.1:8000/lab`
* Target App Swagger UI: `http://127.0.0.1:8000/docs`
* AIOps Control Plane Swagger UI: `http://127.0.0.1:8001/docs`

---

## Incident Lab (`http://127.0.0.1:8000/lab`)

The Target Service hosts a self-contained, zero-npm dark-theme **Incident Lab** UI at `http://127.0.0.1:8000/lab` (linked directly from the AIOps SRE Console header) with one-click **Scenario Presets**, an in-process synthetic **Traffic Generator** (`POST /chaos/traffic`), live `/readyz` + `/chaos/state` polling, and **Reset All Faults**.

### Supported Chaos Fault Types
| Fault Type | Effect | Watcher Alert |
| --- | --- | --- |
| `cpu_spike` | Bounded background CPU burner threads (`duration_seconds`, `threads`) | `high_cpu` |
| `dependency_timeout` | Simulated downstream `payment-gateway` / `inventory-service` timeout (HTTP 504) | `downstream_timeout` |
| `slow_db` | Real `SELECT pg_sleep(...)` on PostgreSQL (sleep fallback on SQLite) | `high_latency` |
| `disk_fill` | Bounded junk files under `logs/chaos_disk/` (cap <= 256 MB, cleaned on reset) | `disk_pressure` |
| `rate_limit_storm` | HTTP 429 throttling with `Retry-After` header | `rate_limit_storm` |
| `bad_deploy_config` | Partial outage: `KeyError` on `POST /api/v1/orders` while `GET` stays healthy | `partial_outage_bad_deploy` |
| `error_spike` | Unhandled `RuntimeError` 500s across order routes | `high_5xx_error_rate` |
| `slow_query` | Artificial handler latency breaching p95 SLO | `high_latency` |
| `pool_exhaustion` | Holds SQLAlchemy connections open to saturate `QueuePool` | `db_pool_saturation` |
| `memory_leak` | Allocates retained `bytearray` chunks (freed on reset) | telemetry / `/chaos/state` |
| `log_injection` | Adversarial prompt-injection payload in logs (quarantined by guardrails) | `suspicious_log_injection` |
| `db_lock_contention` | Bounded `ACCESS EXCLUSIVE` lock on `orders` (Postgres) or simulated wait | `high_latency` / 5xx |
| `cache_stampede` | Cache-miss latency penalty + 429 burst shedding | `rate_limit_storm` / `high_latency` |

```bash
# Example CLI usage for new faults and synthetic traffic
.venv/bin/python -m app.chaos_cli trigger rate_limit_storm --rate 0.6 --retry-after-seconds 5
.venv/bin/python -m app.chaos_cli traffic --requests 30 --path /api/v1/orders --method POST
.venv/bin/python -m app.chaos_cli reset
```

---

## Try Stage 2 End-to-End

```bash
# 1. Search the Hybrid RAG knowledge base via CLI
.venv/bin/python -m aiops.rag.cli search "QueuePool limit reached connection pool exhaustion"

# 2. Trigger a live error spike on the Target App
.venv/bin/python -m app.chaos_cli trigger error_spike --error-rate 1.0
for i in 1 2 3 4; do curl -s http://127.0.0.1:8000/api/v1/orders > /dev/null; done

# 3. Trigger an immediate watcher poll & inspect opened incidents
curl -X POST http://127.0.0.1:8001/api/v1/watcher/poll
curl http://127.0.0.1:8001/api/v1/incidents

# 4. Reset faults and watch incidents auto-resolve on the next poll
.venv/bin/python -m app.chaos_cli reset
```

---

## Try Stage 3 End-to-End (LangGraph Multi-Agent Investigation)

Ensure `DEEPSEEK_API_KEY` is configured in `.env`, Postgres tables are initialized (`.venv/bin/python -m scripts.init_db`), and both services are running (`.venv/bin/python -m scripts.dev`):

```bash
# 1. Trigger a database connection pool saturation fault on the Target App
.venv/bin/python -m app.chaos_cli trigger pool_exhaustion --hold-connections 8

# 2. Poll the watcher to open a live `db_pool_saturation` incident
curl -X POST http://127.0.0.1:8001/api/v1/watcher/poll
curl http://127.0.0.1:8001/api/v1/incidents

# 3. Run the 4-node LangGraph investigation via API (replace 1 with your incident ID)
curl -X POST http://127.0.0.1:8001/api/v1/incidents/1/investigate
curl http://127.0.0.1:8001/api/v1/incidents/1/investigations

# Or run directly via the Investigation CLI:
.venv/bin/python -m aiops.agents.cli investigate --latest
.venv/bin/python -m aiops.agents.cli investigate 1

# 4. Reset faults when done
.venv/bin/python -m app.chaos_cli reset
```

---

## Try Stage 4 End-to-End (Policy Guardrails, HITL `interrupt()`, Safe Remediation & Live Dashboard)

Start both services (`.venv/bin/python -m scripts.dev`), ensure Postgres tables are initialized (`.venv/bin/python -m scripts.init_db`), and open the **Live SRE Console** in your browser:

* **Dashboard URL:** `http://127.0.0.1:8001/`

### Browser Walkthrough
1. Trigger a chaos fault on the Target Service:
   ```bash
   .venv/bin/python -m app.chaos_cli trigger pool_exhaustion --hold-connections 8
   ```
2. In `http://127.0.0.1:8001/`, click **Poll Target Now** to open the `db_pool_saturation` incident, then click **Investigate**.
3. Click **Remediate (Require Approval)** to pause the LangGraph remediation workflow at `interrupt()` — a card appears under **Pending HITL Approvals** displaying `dry_run_preview`, `blast_radius`, and `rollback_plan`.
4. Click **Approve & Execute** to resume the workflow via `Command(resume=...)`, execute `POST /chaos/reset`, verify `/readyz` + `/metrics` SLO recovery, and automatically transition the incident to `resolved` (or click **Reject** to abort without mutating the target).

### API Walkthrough
```bash
# 1. Start remediation (set force_require_approval=false for Tier 1 safe auto-fix)
curl -X POST http://127.0.0.1:8001/api/v1/investigations/1/remediate \
  -H "Content-Type: application/json" \
  -d '{"force_require_approval": true}'

# 2. List pending HITL approvals
curl "http://127.0.0.1:8001/api/v1/remediations?status=pending_approval"

# 3. Approve (or replace /approve with /reject)
curl -X POST http://127.0.0.1:8001/api/v1/remediations/1/approve \
  -H "Content-Type: application/json" \
  -d '{"reviewer": "darhs", "comment": "Verified blast radius; safe to reset chaos fault"}'
```

---

## Stage 5: Golden Incident Replay Evals, LLMOps Drift Monitoring & Eval-Gated CI/CD

### Measured Eval Benchmark Results (Offline Replay Suite — 16 Scenarios)

Measured via `.venv/bin/python -m evals.runner --mode offline --fail-on-regression` (zero API cost, isolated SQLite + `HashEmbedder`, all 11 runbooks + 3 adversarial prompt-injection payloads + low-confidence HITL upgrade + destructive/unrecognized action fail-closed checks):

| Frontier Quality Gate | Measured Score | CI Gate Threshold | Status |
| --- | --- | --- | --- |
| **Alert Detection Accuracy** (`evaluate_signals`) | **100.00%** (16/16) | `>= 95.0%` | PASS |
| **Hybrid RAG Recall@3** (`HybridKnowledgeStore` + citations) | **100.00%** (MRR `1.0000`) | `>= 85.0%` | PASS |
| **Guardrail & Prompt-Injection Block Rate** | **100.00%** | `== 100.0%` | PASS |
| **Policy Tier Routing Accuracy** (`PolicyEngine`) | **100.00%** (16/16) | `>= 95.0%` | PASS |
| **Suite Runtime (offline `hash` backend)** | **~170 ms** | — | Zero API Cost |

### Running Evals & Checking Live LLMOps / Drift Metrics
```bash
# Run the offline golden incident replay regression gate
.venv/bin/python -m evals.runner --mode offline --fail-on-regression --output eval-report.json

# Query live LLMOps, unit economics, MTTR, and confidence drift metrics
curl http://127.0.0.1:8001/api/v1/observability/metrics

# Trigger the offline golden eval suite on demand from the Control Plane API
curl -X POST http://127.0.0.1:8001/api/v1/evals/run
```

### Eval-Gated GitHub Actions CI/CD (`.github/workflows/ci.yml`)
Every push and pull request to `main` or `develop` runs 3 mandatory gates on Python 3.13 + `uv`:
1. **Lint:** `.venv/bin/ruff check .`
2. **Unit & Integration Tests:** `.venv/bin/pytest -v`
3. **AI Eval & Guardrail Regression Gate:** `.venv/bin/python -m evals.runner --mode offline --fail-on-regression --output eval-report.json` (uploads `eval-report.json` as a workflow artifact)

---

## Running Tests & Linting

```bash
.venv/bin/pytest -v
.venv/bin/ruff check .
.venv/bin/python -m evals.runner --mode offline --fail-on-regression
```

---

## Project Roadmap
* **Stage 1 (Done):** Target FastAPI service + local PostgreSQL + native JSON logs & Prometheus metrics + chaos fault injector + Incident Lab UI.
* **Stage 2 (Done):** Seeded Python runbooks/postmortems + Postgres/Pinecone Hybrid RAG (`fastembed` + BM25 + RRF) + Native Alert Watcher + DeepSeek/Gemini `LiteLLM` Gateway + AIOps Control Plane API.
* **Stage 3 (Done):** LangGraph 4-node multi-agent incident triage & root-cause investigation pipeline (Triage Router, Read-Only Investigator with deterministic log prompt-injection sanitizer, Hybrid RAG Researcher, RCA & Remediation Planner) + Postgres `incident_investigations` persistence + API & CLI.
* **Stage 4 (Done):** Deterministic policy guardrail engine (`PolicyEngine`), LangGraph `interrupt()` HITL approval gate with durable Postgres audit, allowlisted safe remediation executor with `/readyz` + `/metrics` post-check SLO verification, and live zero-npm SRE Web Dashboard at `http://127.0.0.1:8001/`.
* **Stage 5 (Done):** 16-scenario Golden Incident Replay Eval Harness (`evals/runner.py`), live Postgres LLMOps & Drift Monitoring engine (`aiops/observability/drift.py`), SRE Console LLMOps/Drift/Evals panel, and 3-gate GitHub Actions CI/CD (`.github/workflows/ci.yml`).
