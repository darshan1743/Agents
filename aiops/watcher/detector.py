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
) -> list[DetectedAlert]:
    """Evaluate live health, Prometheus metrics, and JSON logs against SLO rules."""
    alerts: list[DetectedAlert] = []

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

    return alerts
