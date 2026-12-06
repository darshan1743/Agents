"""Live LLMOps & Drift Monitoring Engine computed directly from Postgres/SQLite telemetry."""

import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import numpy as np
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aiops.models import Incident, IncidentInvestigation, LLMUsageLog, RemediationAction

RECENT_WINDOW_SIZE = 10
MIN_CONFIDENCE_SAMPLES = 3
MIN_DRIFT_DELTA_SAMPLES = 4
MIN_LLM_SAMPLES = 3


class ObservabilityMetricsReport(BaseModel):
    """Live LLMOps unit economics, grounding quality, SRE MTTR, and drift status."""

    llm_total_calls: int = 0
    llm_error_rate: float = 0.0
    llm_fallback_rate: float = 0.0
    llm_p95_latency_ms: float = 0.0
    llm_total_cost_usd: float = 0.0
    avg_cost_per_investigation_usd: float = 0.0

    total_investigations: int = 0
    mean_confidence: float = 0.0
    recent_mean_confidence: float = 0.0
    confidence_drift_delta: float = 0.0
    drift_alert: bool = False
    drift_reasons: list[str] = Field(default_factory=list)
    citation_grounding_rate: float = 0.0

    incidents_open: int = 0
    incidents_resolved: int = 0
    incidents_escalated: int = 0
    mean_time_to_resolve_seconds: float | None = None
    remediation_outcomes: dict[str, int] = Field(default_factory=dict)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _safe_json_loads(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _has_runbook_citation(inv: IncidentInvestigation) -> bool:
    rca = _safe_json_loads(inv.rca_json)
    remediation = _safe_json_loads(inv.remediation_json)
    rca_citations = rca.get("runbook_citations")
    rem_citations = remediation.get("cited_runbooks")
    has_rca = isinstance(rca_citations, list) and any(str(c).strip() for c in rca_citations)
    has_rem = isinstance(rem_citations, list) and any(str(c).strip() for c in rem_citations)
    return has_rca or has_rem


def compute_observability_metrics(db: Session) -> ObservabilityMetricsReport:
    """Compute live LLMOps, confidence drift, citation grounding, and SRE remediation metrics."""
    # 1. LLM usage metrics
    llm_logs = list(db.scalars(select(LLMUsageLog)).all())
    llm_total_calls = len(llm_logs)
    if llm_total_calls > 0:
        error_count = sum(1 for row in llm_logs if not row.success)
        fallback_count = sum(1 for row in llm_logs if row.fallback_used)
        latencies = [float(row.latency_ms or 0.0) for row in llm_logs]
        llm_error_rate = round(error_count / llm_total_calls, 4)
        llm_fallback_rate = round(fallback_count / llm_total_calls, 4)
        llm_p95_latency_ms = round(float(np.percentile(latencies, 95)), 2)
        llm_total_cost_usd = round(sum(float(row.total_cost_usd or 0.0) for row in llm_logs), 6)
    else:
        llm_error_rate = 0.0
        llm_fallback_rate = 0.0
        llm_p95_latency_ms = 0.0
        llm_total_cost_usd = 0.0

    # 2. Investigation confidence drift & citation grounding
    investigations = list(
        db.scalars(
            select(IncidentInvestigation).order_by(
                IncidentInvestigation.created_at.desc(),
                IncidentInvestigation.id.desc(),
            )
        ).all()
    )
    total_investigations = len(investigations)
    if total_investigations > 0:
        all_confidences = [float(inv.confidence or 0.0) for inv in investigations]
        recent_confidences = all_confidences[:RECENT_WINDOW_SIZE]
        mean_confidence = round(sum(all_confidences) / len(all_confidences), 4)
        recent_mean_confidence = round(sum(recent_confidences) / len(recent_confidences), 4)
        confidence_drift_delta = round(recent_mean_confidence - mean_confidence, 4)
        grounded_count = sum(1 for inv in investigations if _has_runbook_citation(inv))
        citation_grounding_rate = round(grounded_count / total_investigations, 4)
        avg_cost_per_investigation_usd = round(llm_total_cost_usd / total_investigations, 6)
    else:
        mean_confidence = 0.0
        recent_mean_confidence = 0.0
        confidence_drift_delta = 0.0
        citation_grounding_rate = 0.0
        avg_cost_per_investigation_usd = 0.0

    # 3. Drift alert evaluation
    drift_reasons: list[str] = []
    if total_investigations >= MIN_CONFIDENCE_SAMPLES and recent_mean_confidence < 0.70:
        drift_reasons.append(
            f"recent_mean_confidence ({recent_mean_confidence:.2f}) < 0.70"
        )
    if total_investigations >= MIN_DRIFT_DELTA_SAMPLES and confidence_drift_delta <= -0.15:
        drift_reasons.append(
            f"confidence_drift_delta ({confidence_drift_delta:+.2f}) <= -0.15"
        )
    if llm_total_calls >= MIN_LLM_SAMPLES and llm_fallback_rate > 0.30:
        drift_reasons.append(
            f"llm_fallback_rate ({llm_fallback_rate:.2%}) > 30%"
        )
    if llm_total_calls >= MIN_LLM_SAMPLES and llm_error_rate > 0.20:
        drift_reasons.append(
            f"llm_error_rate ({llm_error_rate:.2%}) > 20%"
        )
    drift_alert = len(drift_reasons) > 0

    # 4. Incident lifecycle & MTTR metrics
    incidents = list(db.scalars(select(Incident)).all())
    incidents_resolved = sum(1 for inc in incidents if inc.status == "resolved")
    incidents_escalated = sum(1 for inc in incidents if inc.status == "escalated")
    incidents_open = sum(
        1 for inc in incidents if inc.status not in ("resolved", "escalated")
    )

    resolve_durations: list[float] = []
    for inc in incidents:
        if inc.resolved_at is not None and inc.first_seen_at is not None:
            delta = (_to_utc(inc.resolved_at) - _to_utc(inc.first_seen_at)).total_seconds()
            resolve_durations.append(max(0.0, delta))
    mean_time_to_resolve_seconds = (
        round(sum(resolve_durations) / len(resolve_durations), 2)
        if resolve_durations
        else None
    )

    # 5. Remediation outcomes breakdown
    remediations = list(db.scalars(select(RemediationAction)).all())
    outcome_counts = Counter(row.status for row in remediations)
    remediation_outcomes = dict(sorted(outcome_counts.items()))

    return ObservabilityMetricsReport(
        llm_total_calls=llm_total_calls,
        llm_error_rate=llm_error_rate,
        llm_fallback_rate=llm_fallback_rate,
        llm_p95_latency_ms=llm_p95_latency_ms,
        llm_total_cost_usd=llm_total_cost_usd,
        avg_cost_per_investigation_usd=avg_cost_per_investigation_usd,
        total_investigations=total_investigations,
        mean_confidence=mean_confidence,
        recent_mean_confidence=recent_mean_confidence,
        confidence_drift_delta=confidence_drift_delta,
        drift_alert=drift_alert,
        drift_reasons=drift_reasons,
        citation_grounding_rate=citation_grounding_rate,
        incidents_open=incidents_open,
        incidents_resolved=incidents_resolved,
        incidents_escalated=incidents_escalated,
        mean_time_to_resolve_seconds=mean_time_to_resolve_seconds,
        remediation_outcomes=remediation_outcomes,
    )
