import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import structlog
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from aiops.config import AIOpsSettings
from aiops.models import Incident
from aiops.watcher.detector import DetectedAlert, evaluate_signals
from aiops.watcher.parsers import parse_prometheus_metrics, read_recent_log_signals

logger = structlog.get_logger(__name__)


class PollReport(BaseModel):
    polled_at: datetime
    target_url: str
    detected_alerts: int
    opened_incidents: list[int]
    updated_incidents: list[int]
    resolved_incidents: list[int]


class AlertWatcher:
    """Polls target FastAPI telemetry natively and syncs deduplicated incidents in Postgres."""

    def __init__(self, settings: AIOpsSettings, service_name: str = "aiops-target-service") -> None:
        self.settings = settings
        self.service_name = service_name

    def _scrape_target(
        self, client: httpx.Client | None = None
    ) -> tuple[bool, dict[str, Any] | None, str | None, dict[str, Any]]:
        base = self.settings.target_app_url.rstrip("/")
        readyz_ok = False
        readyz_payload: dict[str, Any] | None = None
        readyz_error: str | None = None
        metrics: dict[str, Any] = {}

        own_client = client is None
        http = client or httpx.Client(timeout=5.0)
        try:
            try:
                r_ready = http.get(f"{base}/readyz")
                readyz_payload = r_ready.json()
                readyz_ok = r_ready.status_code == 200
                if not readyz_ok:
                    readyz_error = str(readyz_payload.get("error") or f"HTTP {r_ready.status_code}")
            except Exception as exc:  # noqa: BLE001
                readyz_ok = False
                readyz_error = str(exc)

            try:
                r_metrics = http.get(f"{base}/metrics")
                if r_metrics.status_code == 200:
                    metrics = parse_prometheus_metrics(r_metrics.text)
            except Exception as exc:  # noqa: BLE001
                logger.warning("watcher_metrics_scrape_failed", error=str(exc))
        finally:
            if own_client:
                http.close()

        return readyz_ok, readyz_payload, readyz_error, metrics

    def sync_alerts(self, db: Session, alerts: list[DetectedAlert]) -> PollReport:
        """Deduplicate detected alerts into Postgres incidents and auto-resolve cleared ones."""
        now = datetime.now(UTC)
        active_fingerprints = {a.fingerprint for a in alerts}

        open_rows = list(
            db.scalars(
                select(Incident).where(
                    Incident.status.in_(["open", "investigating", "awaiting_approval"])
                )
            ).all()
        )
        open_by_fp = {row.fingerprint: row for row in open_rows}

        opened_ids: list[int] = []
        updated_ids: list[int] = []
        resolved_ids: list[int] = []

        for alert in alerts:
            existing = open_by_fp.get(alert.fingerprint)
            if existing is None:
                incident = Incident(
                    fingerprint=alert.fingerprint,
                    alert_type=alert.alert_type,
                    severity=alert.severity,
                    status="open",
                    service=alert.service,
                    title=alert.title,
                    summary=alert.summary,
                    evidence_json=json.dumps(alert.evidence),
                    hit_count=1,
                    first_seen_at=now,
                    last_seen_at=now,
                )
                db.add(incident)
                db.flush()
                opened_ids.append(incident.id)
                logger.warning(
                    "incident_opened",
                    incident_id=incident.id,
                    alert_type=alert.alert_type,
                    severity=alert.severity,
                )
            else:
                existing.hit_count += 1
                existing.last_seen_at = now
                existing.summary = alert.summary
                existing.evidence_json = json.dumps(alert.evidence)
                updated_ids.append(existing.id)

        for fp, row in open_by_fp.items():
            if fp not in active_fingerprints:
                row.status = "resolved"
                row.resolved_at = now
                row.last_seen_at = now
                resolved_ids.append(row.id)
                logger.info(
                    "incident_auto_resolved",
                    incident_id=row.id,
                    alert_type=row.alert_type,
                )

        db.commit()
        return PollReport(
            polled_at=now,
            target_url=self.settings.target_app_url,
            detected_alerts=len(alerts),
            opened_incidents=opened_ids,
            updated_incidents=updated_ids,
            resolved_incidents=resolved_ids,
        )

    def poll_once(self, db: Session, client: httpx.Client | None = None) -> PollReport:
        """Run one end-to-end telemetry scrape, alert evaluation, and incident sync."""
        readyz_ok, readyz_payload, readyz_error, metrics = self._scrape_target(client=client)
        log_signals = read_recent_log_signals(Path(self.settings.target_log_file))
        alerts = evaluate_signals(
            service=self.service_name,
            readyz_ok=readyz_ok,
            readyz_payload=readyz_payload,
            readyz_error=readyz_error,
            metrics=metrics,
            log_signals=log_signals,
            error_count_threshold=self.settings.alert_error_count_threshold,
            pool_utilization_threshold=self.settings.alert_pool_utilization_threshold,
            latency_ms_threshold=self.settings.alert_latency_ms_threshold,
        )
        return self.sync_alerts(db=db, alerts=alerts)
