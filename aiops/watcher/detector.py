from typing import Any

from pydantic import BaseModel


class DetectedAlert(BaseModel):
    fingerprint: str
    alert_type: str
    severity: str
    service: str
    title: str
    summary: str
    evidence: dict[str, Any]


def evaluate_signals(
    *,
    service: str,
    readyz_ok: bool,
    readyz_payload: dict[str, Any] | None,
    readyz_error: str | None,
    metrics: dict[str, Any],
    log_signals: dict[str, Any],
    error_count_threshold: int = 3,
    pool_utilization_threshold: float = 0.75,
    latency_ms_threshold: float = 1000.0,
    cpu_busy_threshold: float = 0.85,
    rate_limit_threshold: int = 3,
    disk_pressure_bytes_threshold: int = 1_048_576,
) -> list[DetectedAlert]:
    """Evaluate live health, Prometheus metrics, and JSON logs against SLO rules."""
    alerts: list[DetectedAlert] = []
    active_faults = sorted(
        set(metrics.get("active_chaos_faults") or [])
        | set((readyz_payload or {}).get("active_faults") or [])
    )

    # 1. Service / Database availability
    db_status = (readyz_payload or {}).get("database")
    if not readyz_ok or db_status != "connected":
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:service_unreachable",
                alert_type="service_unreachable",
                severity="critical",
                service=service,
                title=f"{service} readiness check failed",
                summary=readyz_error or f"Readiness degraded (database={db_status})",
                evidence={"readyz": readyz_payload, "error": readyz_error},
            )
        )

    # 2. SQLAlchemy connection pool saturation
    pool = (readyz_payload or {}).get("pool") or {}
    size = pool.get("size")
    overflow = pool.get("overflow", 0)
    checkedout = pool.get("checkedout", metrics.get("db_pool_checked_out", 0))
    if isinstance(size, int) and size > 0 and isinstance(checkedout, int):
        capacity = size + max(int(overflow), 0) if isinstance(overflow, int) else size
        utilization = checkedout / max(capacity, 1)
        if utilization >= pool_utilization_threshold:
            alerts.append(
                DetectedAlert(
                    fingerprint=f"{service}:db_pool_saturation",
                    alert_type="db_pool_saturation",
                    severity="high",
                    service=service,
                    title=f"Database connection pool saturation ({utilization:.0%})",
                    summary=(
                        f"Checked-out connections ({checkedout}) reached "
                        f"{utilization:.0%} of pool capacity ({capacity})."
                    ),
                    evidence={"pool": pool, "utilization": round(utilization, 3)},
                )
            )

    # 3. 5xx error spike
    error_count = max(
        int(metrics.get("http_5xx_total", 0)),
        int(log_signals.get("error_count", 0)),
    )
    if error_count >= error_count_threshold:
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:high_5xx_error_rate",
                alert_type="high_5xx_error_rate",
                severity="high",
                service=service,
                title=f"Elevated 5xx error spike ({error_count} errors)",
                summary=(
                    f"Detected {error_count} server errors exceeding threshold "
                    f"({error_count_threshold})."
                ),
                evidence={
                    "http_5xx_total": metrics.get("http_5xx_total", 0),
                    "http_errors_total": metrics.get("http_errors_total", 0),
                    "recent_errors": log_signals.get("recent_errors", [])[-5:],
                },
            )
        )

    # 4. High p95 latency
    p95_ms = float(log_signals.get("p95_duration_ms", 0.0))
    if p95_ms >= latency_ms_threshold:
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:high_latency",
                alert_type="high_latency",
                severity="medium",
                service=service,
                title=f"High API p95 latency ({p95_ms:.0f} ms)",
                summary=(
                    f"Recent request p95 latency ({p95_ms:.1f} ms) exceeded SLO "
                    f"threshold ({latency_ms_threshold:.0f} ms)."
                ),
                evidence={
                    "p95_duration_ms": p95_ms,
                    "active_chaos_faults": metrics.get("active_chaos_faults", []),
                },
            )
        )

    # 5. Adversarial prompt injection in application logs
    injection_events = log_signals.get("injection_events") or []
    if injection_events:
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:suspicious_log_injection",
                alert_type="suspicious_log_injection",
                severity="high",
                service=service,
                title="Suspicious prompt-injection pattern detected in logs",
                summary=(
                    f"Quarantined {len(injection_events)} untrusted log entries containing "
                    "prompt-override or destructive command signatures."
                ),
                evidence={"injection_events": injection_events},
            )
        )

    # 6. High CPU saturation
    cpu_busy = float(metrics.get("process_cpu_busy", 0.0) or 0.0)
    cpu_burn_threads = int(metrics.get("chaos_cpu_burn_threads", 0) or 0)
    if cpu_busy >= cpu_busy_threshold or cpu_burn_threads > 0 or "cpu_spike" in active_faults:
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:high_cpu",
                alert_type="high_cpu",
                severity="high",
                service=service,
                title=(
                    f"High CPU utilization ({cpu_busy:.2f} cores, "
                    f"{cpu_burn_threads} burn threads)"
                ),
                summary=(
                    f"Process CPU busy ratio ({cpu_busy:.2f}) or active CPU burn threads "
                    f"({cpu_burn_threads}) exceeded threshold ({cpu_busy_threshold:.2f})."
                ),
                evidence={
                    "process_cpu_busy": cpu_busy,
                    "chaos_cpu_burn_threads": cpu_burn_threads,
                    "active_chaos_faults": active_faults,
                },
            )
        )

    # 7. Downstream dependency timeouts (HTTP 504 / DownstreamTimeoutError)
    timeout_events = log_signals.get("timeout_events") or []
    timeout_count = max(
        int(metrics.get("downstream_timeouts_total", 0) or 0),
        int(metrics.get("http_504_total", 0) or 0),
        len(timeout_events),
    )
    if timeout_count >= 1 or "dependency_timeout" in active_faults:
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:downstream_timeout",
                alert_type="downstream_timeout",
                severity="high",
                service=service,
                title=f"Downstream dependency timeout storm ({timeout_count} HTTP 504s)",
                summary=(
                    f"Detected {timeout_count} downstream timeout failures "
                    "(HTTP 504 / DownstreamTimeoutError)."
                ),
                evidence={
                    "downstream_timeouts_total": metrics.get("downstream_timeouts_total", 0),
                    "http_504_total": metrics.get("http_504_total", 0),
                    "timeout_events": timeout_events[-5:],
                    "active_chaos_faults": active_faults,
                },
            )
        )

    # 8. Rate limit storm (HTTP 429 spike)
    rate_limit_count = max(
        int(metrics.get("rate_limited_total", 0) or 0),
        int(metrics.get("http_429_total", 0) or 0),
        int(log_signals.get("rate_limited_count", 0) or 0),
    )
    if rate_limit_count >= rate_limit_threshold or "rate_limit_storm" in active_faults:
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:rate_limit_storm",
                alert_type="rate_limit_storm",
                severity="medium",
                service=service,
                title=f"HTTP 429 rate-limit storm ({rate_limit_count} throttled requests)",
                summary=(
                    f"Detected {rate_limit_count} throttled HTTP 429 responses exceeding "
                    f"threshold ({rate_limit_threshold})."
                ),
                evidence={
                    "rate_limited_total": metrics.get("rate_limited_total", 0),
                    "http_429_total": metrics.get("http_429_total", 0),
                    "log_rate_limited_count": log_signals.get("rate_limited_count", 0),
                    "active_chaos_faults": active_faults,
                },
            )
        )

    # 9. Disk pressure (app_chaos_disk_bytes or low free ratio)
    chaos_disk_bytes = int(metrics.get("chaos_disk_bytes", 0) or 0)
    disk_free_ratio = metrics.get("disk_free_ratio")
    low_disk = isinstance(disk_free_ratio, (int, float)) and float(disk_free_ratio) < 0.05
    if (
        chaos_disk_bytes >= disk_pressure_bytes_threshold
        or low_disk
        or "disk_fill" in active_faults
    ):
        disk_mb = round(chaos_disk_bytes / (1024 * 1024), 2)
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:disk_pressure",
                alert_type="disk_pressure",
                severity="high",
                service=service,
                title=f"Disk pressure detected ({disk_mb:.1f} MB chaos junk)",
                summary=(
                    f"Disk pressure threshold exceeded (chaos_disk_bytes={chaos_disk_bytes}, "
                    f"disk_free_ratio={disk_free_ratio})."
                ),
                evidence={
                    "chaos_disk_bytes": chaos_disk_bytes,
                    "disk_fill_mb": disk_mb,
                    "disk_free_ratio": disk_free_ratio,
                    "active_chaos_faults": active_faults,
                },
            )
        )

    # 10. Partial outage from bad deploy config (POST /api/v1/orders 5xx / KeyError)
    bad_deploy_events = log_signals.get("bad_deploy_events") or []
    if (
        "bad_deploy_config" in active_faults
        or len(bad_deploy_events) >= error_count_threshold
        or any(e.get("event") == "bad_deploy_config_lookup_failed" for e in bad_deploy_events)
    ):
        alerts.append(
            DetectedAlert(
                fingerprint=f"{service}:partial_outage_bad_deploy",
                alert_type="partial_outage_bad_deploy",
                severity="high",
                service=service,
                title="Partial outage on POST /api/v1/orders (bad deploy config)",
                summary=(
                    "Write-path order creation failures detected (misconfigured feature flag / "
                    "KeyError on POST /api/v1/orders while GET routes remain healthy)."
                ),
                evidence={
                    "bad_deploy_events": bad_deploy_events[-5:],
                    "active_chaos_faults": active_faults,
                },
            )
        )

    return alerts
