"""Post-check SLO recovery verifier for executed Stage 4 remediations."""

import time
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, Field

from aiops.config import AIOpsSettings, get_aiops_settings
from aiops.watcher.parsers import parse_prometheus_metrics


class VerificationResult(BaseModel):
    """Typed post-remediation SLO verification outcome."""

    verified_healthy: bool
    skipped: bool = False
    checks: dict[str, Any] = Field(default_factory=dict)
    summary: str
    verified_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PostCheckVerifier:
    """Verifies target service recovery via `/readyz` and `/metrics` after remediation."""

    def __init__(self, settings: AIOpsSettings | None = None) -> None:
        self.settings = settings or get_aiops_settings()

    def verify(
        self,
        action: str,
        *,
        http_client: httpx.Client | None = None,
    ) -> VerificationResult:
        """Run post-check SLO verification for mutating actions."""
        now = datetime.now(UTC)

        if action != "reset_chaos_fault":
            return VerificationResult(
                verified_healthy=True,
                skipped=True,
                checks={
                    "reason": (
                        f"Post-check SLO verification skipped for non-mutating action '{action}'."
                    )
                },
                summary=f"Post-check verification skipped for '{action}'.",
                verified_at=now,
            )

        wait_seconds = max(0.0, float(self.settings.post_check_wait_seconds))
        if wait_seconds > 0.0:
            time.sleep(wait_seconds)

        base = self.settings.target_app_url.rstrip("/")
        own_client = http_client is None
        client = http_client or httpx.Client(timeout=5.0)

        readyz_status: int | None = None
        readyz_payload: dict[str, Any] = {}
        readyz_error: str | None = None
        metrics_status: int | None = None
        metrics_parsed: dict[str, Any] = {}
        metrics_error: str | None = None

        try:
            try:
                r_ready = client.get(f"{base}/readyz")
                readyz_status = r_ready.status_code
                parsed = r_ready.json()
                if isinstance(parsed, dict):
                    readyz_payload = parsed
            except Exception as exc:  # noqa: BLE001
                readyz_error = str(exc)

            try:
                r_metrics = client.get(f"{base}/metrics")
                metrics_status = r_metrics.status_code
                if r_metrics.status_code == 200:
                    metrics_parsed = parse_prometheus_metrics(r_metrics.text)
                else:
                    metrics_error = f"HTTP {r_metrics.status_code}"
            except Exception as exc:  # noqa: BLE001
                metrics_error = str(exc)
        finally:
            if own_client:
                client.close()

        database_status = readyz_payload.get("database")
        database_connected = readyz_status == 200 and database_status == "connected"

        readyz_faults = readyz_payload.get("active_faults")
        readyz_fault_list = (
            [str(f) for f in readyz_faults] if isinstance(readyz_faults, list) else []
        )
        metrics_fault_list = list(metrics_parsed.get("active_chaos_faults", []))
        combined_faults = sorted(set(readyz_fault_list) | set(metrics_fault_list))
        active_faults_cleared = len(combined_faults) == 0

        pool = readyz_payload.get("pool") if isinstance(readyz_payload.get("pool"), dict) else {}
        size = pool.get("size")
        overflow = pool.get("overflow", 0)
        checkedout = pool.get("checkedout", metrics_parsed.get("db_pool_checked_out", 0))
        pool_utilization: float | None = None
        pool_utilization_ok = True
        if isinstance(size, int) and size > 0 and isinstance(checkedout, int):
            capacity = size + max(int(overflow), 0) if isinstance(overflow, int) else size
            pool_utilization = round(checkedout / max(capacity, 1), 4)
            pool_utilization_ok = pool_utilization <= self.settings.post_check_max_pool_utilization

        verified_healthy = (
            database_connected and active_faults_cleared and pool_utilization_ok
        )

        failed_reasons: list[str] = []
        if not database_connected:
            failed_reasons.append(
                f"database={database_status!r} "
                f"(readyz_status={readyz_status}, error={readyz_error})"
            )
        if not active_faults_cleared:
            failed_reasons.append(f"active_faults still present: {combined_faults}")
        if not pool_utilization_ok:
            failed_reasons.append(
                f"pool_utilization={pool_utilization:.2%} exceeds max "
                f"{self.settings.post_check_max_pool_utilization:.0%}"
            )

        summary = (
            "Post-check SLO verification PASSED: database connected, active_faults cleared, "
            "and pool utilization within threshold."
            if verified_healthy
            else f"Post-check SLO verification FAILED: {'; '.join(failed_reasons)}."
        )

        return VerificationResult(
            verified_healthy=verified_healthy,
            skipped=False,
            checks={
                "readyz_status_code": readyz_status,
                "readyz_error": readyz_error,
                "database": database_status,
                "database_connected": database_connected,
                "active_faults": combined_faults,
                "active_faults_cleared": active_faults_cleared,
                "metrics_status_code": metrics_status,
                "metrics_error": metrics_error,
                "pool": pool,
                "pool_utilization": pool_utilization,
                "max_pool_utilization": self.settings.post_check_max_pool_utilization,
                "pool_utilization_ok": pool_utilization_ok,
            },
            summary=summary,
            verified_at=datetime.now(UTC),
        )
