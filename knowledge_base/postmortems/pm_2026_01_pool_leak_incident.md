---
doc_id: pm_2026_01_pool_leak_incident
title: Postmortem - Order API Outage from SQLAlchemy Connection Leak
doc_type: postmortem
service: aiops-target-service
component: database
severity: critical
tags: [postmortem, sqlalchemy, pool_exhaustion, outage, lessons_learned]
---

## Incident Summary
On 2026-01-14, `aiops-target-service` experienced a 14-minute outage on `POST /api/v1/orders`. All incoming requests timed out after 5 seconds with `QueuePool limit of size 5 overflow 5 reached`.

## Root Cause Analysis
A helper function called `engine.connect()` directly without a `with` block or `conn.close()` on an exception path. Under normal load, 10 consecutive failed requests exhausted all 5 base connections plus 5 overflow connections, starving `/readyz` and `/api/v1/orders`.

## Resolution and Verification
On-call engineers identified `pool.checkedout == 10` via `/readyz`, recycled the affected worker process to release orphaned connections, and patched the helper to use FastAPI's `Depends(get_db)` generator. Recovery was verified when `app_db_pool_checked_out` returned to `0` and 5xx errors dropped to zero.

## Action Items
- Monitor `app_db_pool_checked_out` continuously and alert whenever utilization exceeds 75%.
- Require automated unit tests verifying connection release on error paths.
- Ground AIOps triage agents on this postmortem and `rb_001_db_pool_exhaustion` for rapid MTTD under 60 seconds.
