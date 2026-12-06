---
doc_id: rb_007_dependency_timeout
title: Runbook - Downstream Dependency Timeout (HTTP 504)
doc_type: runbook
service: aiops-target-service
component: dependencies
severity: high
tags: [504, timeout, dependency_timeout, downstream_timeout, payment-gateway, inventory-service]
---

## Symptoms
Order API requests fail with HTTP 504 Gateway Timeout and `DownstreamTimeoutError` payloads referencing `payment-gateway` or `inventory-service`. Prometheus metrics show increasing `app_downstream_timeouts_total` and `app_http_requests_total{status_code="504"}`, and `logs/app.jsonl` contains `downstream_timeout` error events.

## Diagnostic Checks
1. Scrape `GET /metrics` and check `app_downstream_timeouts_total` by `dependency` label alongside `app_http_requests_total{status_code="504"}`.
2. Filter `logs/app.jsonl` for `event == "downstream_timeout"` or `error_type == "DownstreamTimeoutError"` to identify the failing upstream dependency and `timeout_ms`.
3. Inspect `GET /chaos/state` to confirm whether `dependency_timeout` is active.
4. Verify upstream dependency status pages, circuit-breaker state, and outbound socket pool health.

## Root Causes
- Active `dependency_timeout` chaos fault simulating payment or inventory gateway stalls.
- Upstream payment-gateway or inventory-service degradation causing requests to exceed client deadline.
- Missing circuit breaker or aggressive retry storm amplifying upstream tail latency.

## Safe Remediation
- **Tier 1 (L1 Auto-Fix if confirmed chaos fault):** Execute `POST /chaos/reset` (`reset_chaos_fault`) to clear `dependency_timeout` and verify HTTP 504 rate returns to 0% on subsequent requests.
- **Tier 2 (L2 Requires HITL Approval):** Enable fallback/circuit-breaker mode for the degraded dependency or adjust upstream timeout budgets via controlled config rollout.

## Escalation and Rollback
If HTTP 504 errors persist after clearing chaos faults, page the Payments/Dependencies on-call owner with failing `request_id` samples and `dependency` latency histograms.
