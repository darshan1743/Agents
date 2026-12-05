# AIOps Frontier — Zero-Docker Autonomous Incident Triage & Remediation

A production-grade Python AIOps platform designed to run **100% locally with zero Docker containers**, backed only by **Python + local PostgreSQL**.

---

## Requirements (Phase 1)

### System Prerequisites
* **Python:** `3.12` or `3.13` (recommended; managed via `uv` or `venv`)
* **PostgreSQL:** Local PostgreSQL installation (e.g., Homebrew PostgreSQL on macOS)
* **No Docker / No Redis required** — PostgreSQL serves as the single persistence layer for application data, incident telemetry, and (in later phases) LangGraph checkpointing and vector search (`pgvector`).

### Functional Requirements (Phase 1 — Target Service & Telemetry)
1. **Production-Style FastAPI Service** with SQLAlchemy 2.0 + `psycopg` v3 connection pooling.
2. **Native Observability (No Docker Stack Needed):**
   * Structured JSON logs written to both `stdout` and rotating `logs/app.jsonl` (queryable by Phase 2 AIOps agents).
   * Native Prometheus metrics endpoint at `GET /metrics` (request counts, latency histograms, 5xx errors, DB pool utilization, active faults).
   * Liveness (`GET /healthz`) and database-aware readiness (`GET /readyz`) probes.
3. **Realistic Fault Injection (Chaos Engine):**
   * Trigger real Python failure modes (`error_spike`, `slow_query`, `pool_exhaustion`, `memory_leak`, `log_injection`) via HTTP or CLI and record events in Postgres for AIOps correlation.

---

## Local Setup (macOS + Fresh PostgreSQL)

### 1. Start PostgreSQL and Create the Database
```bash
# Start Homebrew PostgreSQL (if not already running)
brew services start postgresql@18   # or: brew services start postgresql

# Create the local application database
createdb aiops_app
```

### 2. Configure Environment Variables
```bash
cp .env.example .env
# Update DATABASE_URL in .env if your local Postgres user/port differs
```

### 3. Install Python Dependencies
Using `uv` (recommended):
```bash
uv sync --python 3.13
```

Or using `pip`:
```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4. Initialize Tables & Run the FastAPI App
```bash
# Verify Postgres connectivity and create tables
uv run python -m scripts.init_db

# Start the FastAPI service
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive API docs are available at `http://127.0.0.1:8000/docs`.

---

## Quick Verification & Chaos Testing

```bash
# Liveness, readiness, and Prometheus metrics
curl http://127.0.0.1:8000/healthz
curl http://127.0.0.1:8000/readyz
curl http://127.0.0.1:8000/metrics

# Create and list orders
curl -X POST http://127.0.0.1:8000/api/v1/orders \
  -H "Content-Type: application/json" \
  -d '{"customer_email":"ops@example.com","item_name":"A100 Node","quantity":2,"unit_price_cents":12000}'

curl http://127.0.0.1:8000/api/v1/orders

# Trigger a simulated production error spike via CLI
uv run python -m app.chaos_cli trigger error_spike --error-rate 1.0

# Reset all active faults
uv run python -m app.chaos_cli reset
```

---

## Running Tests & Linting

```bash
uv run pytest
uv run ruff check .
```

---

## Project Roadmap
* **Phase 1 (Current):** Target Python FastAPI service + local PostgreSQL + native JSON logs & Prometheus metrics + chaos fault injector.
* **Phase 2:** Hybrid RAG knowledge base over Python runbooks & postmortems (Postgres/BM25 + local embeddings).
* **Phase 3:** LangGraph multi-agent incident triage & root-cause investigation pipeline.
* **Phase 4:** Deterministic guardrail policy engine, HITL approval gate, and safe auto-remediation.
* **Phase 5:** Native observability (`arize-phoenix` / OTel) + eval-gated GitHub Actions CI/CD.
