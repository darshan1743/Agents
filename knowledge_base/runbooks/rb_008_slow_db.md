---
doc_id: rb_008_slow_db
title: Runbook - Slow Database Queries (pg_sleep / Lock Wait)
doc_type: runbook
service: aiops-target-service
component: database
severity: medium
tags: [postgresql, slow_db, pg_sleep, latency, high_latency, database]
---

## Symptoms
End-to-end p95 latency on `/api/v1/orders` breaches the 1000 ms SLO threshold while database connections remain active longer than normal. Structured logs show `chaos_slow_db_delay` entries (with `dialect="postgresql"` or `"sqlite"`) and high `duration_ms` values on `http_request_completed`.

## Diagnostic Checks
1. Inspect `GET /chaos/state` and `GET /metrics` for `app_active_chaos_faults{fault_type="slow_db"}`.
2. Review `logs/app.jsonl` for `chaos_slow_db_delay` and compute recent p95 `duration_ms`.
3. On PostgreSQL, query `pg_stat_activity` for active queries executing `pg_sleep` or waiting on IO/locks, and check `pg_stat_statements` for top mean execution time.
4. Compare `pool.checkedout` in `GET /readyz` to ensure slow queries are not cascading into connection pool exhaustion.

## Root Causes
- Active `slow_db` chaos fault executing `SELECT pg_sleep(...)` on each order request.
- Missing PostgreSQL index causing sequential scans on growing `orders` tables.
- Unbounded `VACUUM` / checkpoint IO contention or unoptimized ORM query patterns.

## Safe Remediation
- **Tier 1 (L1 Auto-Fix if confirmed chaos fault):** Execute `POST /chaos/reset` (`reset_chaos_fault`) to stop injecting `slow_db` SQL sleeps and verify p95 latency drops below 250 ms.
- **Tier 2 (L2 Requires HITL Approval):** Run `EXPLAIN (ANALYZE, BUFFERS)` on slow statements and apply a reviewed index migration or statement timeout update.

## Escalation and Rollback
Never run destructive DDL or terminate arbitrary database sessions without DBA review. If p95 latency stays above 1000 ms after clearing `slow_db`, escalate to Database Reliability Engineering with the slow query digest.
