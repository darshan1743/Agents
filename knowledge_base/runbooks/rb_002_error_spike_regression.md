---
doc_id: rb_002_error_spike_regression
title: Runbook - 5xx HTTP Exception Spike and Regression
doc_type: runbook
service: aiops-target-service
component: api
severity: high
tags: [fastapi, 5xx, error_spike, runtimeerror, keyerror, rollback]
---

## Symptoms
Sudden surge in HTTP 500 responses on `/api/v1/orders` accompanied by elevated `app_http_errors_total` and `app_http_requests_total{status_code="500"}`. Logs in `logs/app.jsonl` show repeated `unhandled_request_exception` events such as `RuntimeError: Simulated production regression: KeyError('pricing_tier')`.

## Diagnostic Checks
1. Scrape `GET /metrics` and check `app_http_errors_total` grouped by `path` and `error_type`.
2. Read the last 50 lines of `logs/app.jsonl` filtered by `level == "error"` to extract exact exception classes and tracebacks.
3. Correlate the spike start timestamp against recent git commits (`git log -n 5`) and `incident_events` records in PostgreSQL.
4. Inspect `GET /chaos/state` to verify whether `error_spike` is active.

## Root Causes
- Bad deployment introducing an unhandled `KeyError`, `AttributeError`, or schema mismatch on a hot API route.
- Downstream dependency returning unexpected payloads without defensive Pydantic validation.
- Feature flag or configuration change activating broken code paths.

## Safe Remediation
- **Tier 1 (L1 Safe Mitigation):** If triggered by an active fault/feature flag (`error_spike`), disable/reset via `POST /chaos/reset` and verify 5xx rate returns to 0%.
- **Tier 2 (L2 Requires HITL Approval):** Revert the offending commit (`git revert`) and restart the FastAPI service after running `pytest`.

## Escalation and Rollback
Never auto-merge or force-push code rollbacks without human approval. If error rate stays above 5% after mitigation, escalate to the service owner with the exact stack trace, failing endpoint, and suspect commit SHA.
