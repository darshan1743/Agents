---
doc_id: rb_011_bad_deploy_config
title: Runbook - Bad Deploy Config and Partial Write-Path Outage
doc_type: runbook
service: aiops-target-service
component: api
severity: high
tags: [bad_deploy_config, partial_outage, keyerror, config, feature_flag, rollback, orders]
---

## Symptoms
Write requests to `POST /api/v1/orders` fail with HTTP 500 `KeyError` (e.g., missing `PRICING_V2_ENDPOINT` feature flag) while read endpoints (`GET /api/v1/orders`, `GET /healthz`, `GET /readyz`) remain completely healthy. Logs in `logs/app.jsonl` show `bad_deploy_config_lookup_failed` and `unhandled_request_exception` (`error_type="KeyError"`) scoped to `POST /api/v1/orders`.

## Diagnostic Checks
1. Inspect `GET /chaos/state` for `bad_deploy_config` and verify `affected_route == "POST /api/v1/orders"`.
2. Filter `logs/app.jsonl` for `bad_deploy_config_lookup_failed` and `error_type == "KeyError"` to identify the missing `config_key` and `deploy_version`.
3. Confirm partial-outage blast radius by testing `GET /api/v1/orders` (healthy 200) vs `POST /api/v1/orders` (failing 500).
4. Correlate failure onset with the latest deployment or feature-flag rollout.

## Root Causes
- Active `bad_deploy_config` chaos fault simulating a missing environment variable / feature flag on order creation.
- Production release referencing a new required config key (`PRICING_V2_ENDPOINT`) not yet populated in the runtime environment.
- Canary or hotfix deployment missing schema/config validation during startup.

## Safe Remediation
- **Tier 1 (L1 Auto-Fix if confirmed chaos fault):** Execute `POST /chaos/reset` (`reset_chaos_fault`) to clear `bad_deploy_config` and verify `POST /api/v1/orders` returns HTTP 201 again.
- **Tier 2 (L2 Requires HITL Approval):** Revert the offending deployment (`git revert`) or restore the missing feature-flag configuration via approved change ticket and restart the service.

## Escalation and Rollback
Never force-push or auto-revert production branches without human approval. If `POST /api/v1/orders` continues failing after clearing chaos faults, escalate to the Release Engineering / Orders team with the failing `config_key`, `deploy_version`, and traceback.
