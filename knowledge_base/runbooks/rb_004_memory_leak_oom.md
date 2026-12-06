---
doc_id: rb_004_memory_leak_oom
title: Runbook - Python Worker Memory Leak and OOM Risk
doc_type: runbook
service: aiops-target-service
component: runtime
severity: high
tags: [memory_leak, oom, python, rss, worker]
---

## Symptoms
Resident memory (RSS) grows steadily without returning to baseline after request completion. `logs/app.jsonl` records `chaos_fault_enabled` with `fault_type="memory_leak"` or growing `total_leaked_mb`, and `GET /chaos/state` reports elevated `leaked_mb_approx`.

## Diagnostic Checks
1. Inspect `GET /chaos/state` for `leaked_mb_approx` and active `memory_leak` fault state.
2. Check `logs/app.jsonl` for memory warning entries and correlate with recent traffic or deployment timestamps.
3. Measure Python process RSS memory (`ps -o rss= -p <pid>`) over a 60-second window to confirm monotonic growth.

## Root Causes
- Unbounded in-memory caches, module-level lists, or global dictionaries accumulating request payloads or large byte buffers.
- Reference cycles holding large objects across request lifecycles.

## Safe Remediation
- **Tier 1 (L1 Safe Mitigation):** If confirmed via `memory_leak` chaos state, clear retained buffers via `POST /chaos/reset` and verify `leaked_mb_approx` returns to `0`.
- **Tier 2 (L2 Requires HITL Approval):** Perform a rolling restart of the uvicorn process and open an engineering ticket with `tracemalloc` allocation diff.

## Escalation and Rollback
If memory continues climbing after clearing buffers or restarting, escalate to Platform Engineering and attach a `tracemalloc` top-10 snapshot.
