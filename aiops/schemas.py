from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class RagSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    component: str | None = None
    doc_type: str | None = None
    service: str | None = None


class IncidentRead(BaseModel):
    id: int
    fingerprint: str
    alert_type: str
    severity: str
    status: str
    service: str
    title: str
    summary: str
    evidence: dict[str, Any]
    hit_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None = None


class LLMStatusResponse(BaseModel):
    primary_model: str
    reasoning_model: str
    fallback_model: str
    deepseek_configured: bool
    gemini_configured: bool
    total_calls: int
    fallback_calls: int
    total_cost_usd: float


class InvestigationRead(BaseModel):
    id: int
    incident_id: int
    status: str
    root_cause_summary: str
    confidence: float
    recommended_tier: str
    triage: dict[str, Any]
    rca: dict[str, Any]
    remediation: dict[str, Any]
    evidence: dict[str, Any]
    agent_trace: list[dict[str, Any]]
    created_at: datetime
