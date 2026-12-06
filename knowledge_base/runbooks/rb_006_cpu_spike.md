---
doc_id: rb_006_cpu_spike
title: Runbook - High CPU Saturation and Runaway Worker Threads
doc_type: runbook
service: aiops-target-service
component: compute
severity: high
tags: [cpu, cpu_spike, high_cpu, threads, saturation, latency]
---

## Symptoms
Process CPU utilization spikes above 85% (`app_process_cpu_busy >= 0.85`), accompanied by elevated `app_chaos_cpu_burn_threads` and rising request latency across `/api/v1/orders`. Alert watcher opens a `high_cpu` incident and `/chaos/state` may show `cpu_spike` active with live burner threads.

## Diagnostic Checks
1. Scrape `GET /metrics` and inspect `app_process_cpu_busy`, `app_chaos_cpu_burn_threads`, and `app_active_chaos_faults{fault_type="cpu_spike"}`.
2. Inspect `GET /chaos/state` to check `cpu_burn_threads` and whether `cpu_spike` is currently active.
3. Review `logs/app.jsonl` for `chaos_fault_enabled` (`fault_type="cpu_spike"`) or slow request completions during the CPU window.
4. On the host, inspect per-thread CPU usage (`top -pid <uvicorn_pid>` or `py-spy top`) to confirm whether CPU time is spent in a runaway loop or regex/serialization hot path.

## Root Causes
- Active `cpu_spike` chaos fault spawning background compute burner threads.
- Infinite loop, catastrophic regex backtracking, or unindexed in-memory sorting on a hot FastAPI route.
- Excessive synchronous JSON/compression work starving the uvicorn event loop and worker threadpool.

## Safe Remediation
- **Tier 1 (L1 Auto-Fix if confirmed chaos fault):** Execute `POST /chaos/reset` (`reset_chaos_fault`) to immediately signal stop events to all CPU burner threads and verify `app_active_chaos_faults{fault_type="cpu_spike"} == 0` and `cpu_burn_threads == 0`.
- **Tier 2 (L2 Requires HITL Approval):** Gracefully recycle the uvicorn worker process or scale worker concurrency while profiling the offending endpoint.

## Escalation and Rollback
If `app_process_cpu_busy` remains above 0.85 for more than 60 seconds after resetting active faults, capture a 15-second CPU flamegraph and escalate to the Platform SRE on-call engineer.
