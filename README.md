# AIOps Frontier — Zero-Docker Autonomous Incident Triage & Remediation

A production-grade Python AIOps platform designed to run **100% locally with zero Docker containers**, backed only by **Python 3.13 + local PostgreSQL 18**.

---

## Architecture (Zero-Docker Native Stack)

* **Local PostgreSQL 18 (`brew services`):** Single persistence layer for target app data, incident state, hybrid RAG chunks/embeddings, and LLM usage audit logs.
* **Target Service (`:8000` — `app/main.py`):** Production-style FastAPI service with SQLAlchemy connection pooling, native Prometheus `/metrics`, structured JSON logs (`logs/app.jsonl`), and a chaos fault-injection engine.
* **AIOps Control Plane (`:8001` — `aiops/api.py`):**
  * **Hybrid RAG (`aiops/rag/`):** Section-aware Markdown chunker, zero-cost local `fastembed` ONNX embeddings (`BAAI/bge-small-en-v1.5`), BM25 lexical ranking, and Reciprocal Rank Fusion (RRF) with strict chunk-ID citations.
  * **Native Alert Watcher (`aiops/watcher/`):** Polls `/readyz`, `/metrics`, and `logs/app.jsonl` without Docker Prometheus/Alertmanager/Loki, deduplicating alerts into Postgres `incidents` and auto-resolving cleared faults.
  * **Multi-Model LLM Gateway (`aiops/llm/`):** `LiteLLM` router configured for **DeepSeek API** primary (`deepseek/deepseek-chat` & `deepseek/deepseek-reasoner`) with automatic **Gemini API** (`gemini/gemini-2.5-flash`) fallback and Postgres cost/token logging.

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

# Index seeded Python runbooks & postmortems into Postgres Hybrid RAG
.venv/bin/python -m aiops.rag.cli index
```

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

## Running Tests & Linting

```bash
.venv/bin/pytest -v
.venv/bin/ruff check .
```

---

## Project Roadmap
* **Stage 1 (Done):** Target FastAPI service + local PostgreSQL + native JSON logs & Prometheus metrics + chaos fault injector.
* **Stage 2 (Done):** Seeded Python runbooks/postmortems + Postgres Hybrid RAG (`fastembed` + BM25 + RRF) + Native Alert Watcher + DeepSeek/Gemini `LiteLLM` Gateway + AIOps Control Plane API.
* **Stage 3 (Next):** LangGraph multi-agent incident triage & root-cause investigation pipeline (Router, Log/Metric Investigator, RAG Researcher, Remediation Planner).
* **Stage 4:** Deterministic guardrail policy engine, HITL approval gate (LangGraph `interrupt()` + approval UI), and safe auto-remediation with post-check verification.
* **Stage 5:** Native LLM observability (`arize-phoenix`) + golden incident replay eval suite + eval-gated GitHub Actions CI/CD.
