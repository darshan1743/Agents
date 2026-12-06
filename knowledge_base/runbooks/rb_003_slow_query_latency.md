---
doc_id: rb_003_slow_query_latency
title: Runbook - High API Latency and Slow Queries
doc_type: runbook
service: aiops-target-service
component: performance
severity: medium
tags: [latency, slow_query, p95, postgres, performance]
---

## Symptoms
End-to-end latency on `/api/v1/orders` rises above 1000 ms. `logs/app.jsonl` shows `http_request_completed` entries with high `duration_ms` or `chaos_slow_query_delay` warnings, and `app_http_request_duration_seconds` histogram buckets shift into the 2.5s–5.0s range.

## Diagnostic Checks
1. Inspect recent `duration_ms` values in `logs/app.jsonl` to determine whether latency affects all routes or a single endpoint.
2. Check `GET /readyz` to rule out database connection pool queueing as the latency source.
3. Inspect `GET /chaos/state` for active `slow_query` fault injection.
4. For live PostgreSQL queries, check missing indexes or sequential scans via `EXPLAIN ANALYZE`.

## Root Causes
- Unindexed `WHERE` or `ORDER BY` predicates on growing PostgreSQL tables.
- Blocking synchronous `time.sleep()` or network calls inside FastAPI request handlers.
- Connection pool contention causing requests to wait up to `DB_POOL_TIMEOUT` before executing SQL.

## Safe Remediation
- **Tier 1 (L1 Safe Mitigation):** If caused by `slow_query` fault injection, reset via `POST /chaos/reset` and confirm p95 latency drops below 250 ms across 5 synthetic health/list probes.
- **Tier 2 (L2 Requires HITL Approval):** Add concurrent PostgreSQL index (`CREATE INDEX CONCURRENTLY`) or tune worker concurrency.

## Escalation and Rollback
If p95 latency remains above 1500 ms with healthy pool stats, escalate to Backend Performance Engineering with slow query samples and request IDs.
