---
doc_id: rb_001_db_pool_exhaustion
title: Runbook - SQLAlchemy Connection Pool Exhaustion
doc_type: runbook
service: aiops-target-service
component: database
severity: high
tags: [sqlalchemy, postgresql, queuepool, pool_exhaustion, timeout]
---

## Symptoms
Requests to `/api/v1/orders` hang or fail with `sqlalchemy.exc.TimeoutError: QueuePool limit of size X overflow Y reached`. The `/readyz` endpoint reports `pool.checkedout` at or near `DB_POOL_SIZE + DB_MAX_OVERFLOW`, and the Prometheus metric `app_db_pool_checked_out` remains pinned at maximum capacity.

## Diagnostic Checks
1. Inspect `GET /readyz` and compare `pool.checkedout` against `pool.size` and `pool.overflow`.
2. Query `logs/app.jsonl` for `QueuePool`, `pool_exhaustion`, or `TimeoutError` entries.
3. Check active faults via `GET /chaos/state` to confirm whether a leaked-connection simulation is active.
4. On PostgreSQL, inspect `pg_stat_activity` for long-running `idle in transaction` sessions.

## Root Causes
- Unclosed SQLAlchemy sessions or connections acquired outside a `with` context manager or FastAPI `Depends(get_db)` generator.
- Long-running synchronous work performed while holding an open database transaction.
- Traffic burst exceeding `DB_POOL_SIZE` + `DB_MAX_OVERFLOW` without connection recycling.

## Safe Remediation
- **Tier 1 (L1 Auto-Fix if confirmed leaked/chaos fault):** Release leaked connections or reset active fault via `POST /chaos/reset`, then verify `pool.checkedout` drops below 20% utilization within 30 seconds.
- **Tier 2 (L2 Requires HITL Approval):** Gracefully recycle the uvicorn worker process or adjust `DB_POOL_SIZE` / `DB_POOL_TIMEOUT` and redeploy.

## Escalation and Rollback
If `pool.checkedout` remains above 80% for more than 60 seconds after remediation, escalate to the Database Reliability on-call engineer with the recent `logs/app.jsonl` traceback excerpt and `pg_stat_activity` snapshot.
