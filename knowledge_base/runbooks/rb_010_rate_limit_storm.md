---
doc_id: rb_010_rate_limit_storm
title: Runbook - HTTP 429 Rate Limit Storm and Request Shedding
doc_type: runbook
service: aiops-target-service
component: traffic
severity: medium
tags: [429, rate_limit, rate_limit_storm, throttling, retry-after, traffic]
---

## Symptoms
Clients receive a sudden wave of HTTP 429 Too Many Requests responses with `Retry-After` headers. Prometheus counters `app_rate_limited_total` and `app_http_requests_total{status_code="429"}` climb rapidly, and `logs/app.jsonl` records `request_rate_limited` warnings. Alert watcher opens a `rate_limit_storm` incident.

## Diagnostic Checks
1. Scrape `GET /metrics` and inspect `app_rate_limited_total` by `reason` label and `app_http_requests_total{status_code="429"}`.
2. Inspect `GET /chaos/state` to check whether `rate_limit_storm` (or `cache_stampede`) is active.
3. Review `logs/app.jsonl` for `event == "request_rate_limited"` to determine affected routes, `reason`, and `retry_after_seconds`.
4. Check whether synthetic load or a single noisy tenant/client is driving abnormal request volume.

## Root Causes
- Active `rate_limit_storm` chaos fault throttling a configured fraction of requests.
- Flash-sale / Black Friday traffic surge exceeding per-route token bucket limits.
- Misconfigured client retry loops ignoring `Retry-After` headers and amplifying request volume.

## Safe Remediation
- **Tier 1 (L1 Auto-Fix if confirmed chaos fault):** Execute `POST /chaos/reset` (`reset_chaos_fault`) to disable `rate_limit_storm` and verify HTTP 2xx/201 success rate recovers immediately.
- **Tier 2 (L2 Requires HITL Approval):** Adjust rate-limit quotas, enable per-tenant isolation, or add temporary capacity via reviewed configuration change.

## Escalation and Rollback
If 429 responses continue after fault reset, coordinate with Traffic Engineering and API Gateway owners to distinguish legitimate traffic spikes from abusive bot floods before raising limits.
