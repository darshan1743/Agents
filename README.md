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

* Target App Swagger UI: `http://127.0.0.1:8000/docs`
* AIOps Control Plane Swagger UI: `http://127.0.0.1:8001/docs`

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

## Running Tests & Linting

```bash
.venv/bin/pytest -v
.venv/bin/ruff check .
```

---

## Project Roadmap
* **Stage 1 (Done):** Target FastAPI service + local PostgreSQL + native JSON logs & Prometheus metrics + chaos fault injector.
* **Stage 2 (Done):** Seeded Python runbooks/postmortems + Postgres Hybrid RAG (`fastembed` + BM25 + RRF) + Native Alert Watcher + DeepSeek/Gemini `LiteLLM` Gateway + AIOps Control Plane API.
* **Stage 3 (Done):** LangGraph 4-node multi-agent incident triage & root-cause investigation pipeline (Triage Router, Read-Only Investigator with deterministic log prompt-injection sanitizer, Hybrid RAG Researcher, RCA & Remediation Planner) + Postgres `incident_investigations` persistence + API & CLI.
* **Stage 4 (Next):** Deterministic guardrail policy engine, HITL approval gate (LangGraph `interrupt()` + approval UI), and safe auto-remediation with post-check verification.
* **Stage 5:** Native LLM observability (`arize-phoenix`) + golden incident replay eval suite + eval-gated GitHub Actions CI/CD.
