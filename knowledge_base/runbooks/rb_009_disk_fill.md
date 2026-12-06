---
doc_id: rb_009_disk_fill
title: Runbook - Disk Pressure and Unbounded Log/Temp File Growth
doc_type: runbook
service: aiops-target-service
component: storage
severity: high
tags: [disk, disk_fill, disk_pressure, storage, logs, capacity]
---

## Symptoms
Prometheus metric `app_chaos_disk_bytes` exceeds the disk pressure threshold (or `app_disk_free_ratio` drops dangerously low). Alert watcher opens a `disk_pressure` incident and `/chaos/state` reports elevated `disk_fill_mb` under `logs/chaos_disk/`.

## Diagnostic Checks
1. Scrape `GET /metrics` and check `app_chaos_disk_bytes`, `app_disk_free_ratio`, and `app_active_chaos_faults{fault_type="disk_fill"}`.
2. Inspect `GET /chaos/state` to verify `disk_fill_mb` and the `disk_fill` fault path.
3. Check disk usage in the service log directory (`du -sh logs/` and `df -h .`) to confirm whether junk files or unrotated JSONL logs are consuming capacity.
4. Verify that PostgreSQL WAL and temp files are not simultaneously filling the local volume.

## Root Causes
- Active `disk_fill` chaos fault writing bounded junk `.bin` files into `logs/chaos_disk/`.
- Missing log rotation on `logs/app.jsonl` during a high-volume error storm.
- Orphaned temporary export or crash dump files left behind by worker processes.

## Safe Remediation
- **Tier 1 (L1 Auto-Fix if confirmed chaos fault):** Execute `POST /chaos/reset` (`reset_chaos_fault`) to cleanly remove `logs/chaos_disk/` junk files and confirm `app_chaos_disk_bytes == 0` and `disk_fill_mb == 0.0`.
- **Tier 2 (L2 Requires HITL Approval):** Rotate and compress oversized `logs/app.jsonl` archives via approved logrotate policy or expand host storage volume.

## Escalation and Rollback
Never run recursive `rm -rf` commands on arbitrary directories. If free disk ratio stays below 10% after clearing `disk_fill`, escalate to Infrastructure SRE immediately to prevent PostgreSQL write failures.
