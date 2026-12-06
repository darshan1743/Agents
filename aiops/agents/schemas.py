"""Strict Pydantic v2 schemas for the Stage 3 LangGraph investigation pipeline."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

SeverityLevel = Literal["critical", "high", "medium", "low"]
RemediationTier = Literal[
    "tier0_observe",
    "tier1_safe_autofix",
    "tier2_hitl_approval",
    "escalate",
]


class TriageClassification(BaseModel):
    severity: SeverityLevel
    category: str = Field(..., min_length=1, max_length=120)
    suspected_component: str = Field(..., min_length=1, max_length=120)
    needs_security_escalation: bool = False
    rag_queries: list[str] = Field(default_factory=list)
    rationale: str = Field(..., min_length=1)

    @field_validator("severity", mode="before")
    @classmethod
    def _normalize_severity(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class RootCauseAnalysis(BaseModel):
    root_cause_summary: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence_points: list[str] = Field(default_factory=list)
    runbook_citations: list[str] = Field(default_factory=list)
    alternative_hypotheses: list[str] = Field(default_factory=list)
    security_warning: str | None = None


class RemediationRecommendation(BaseModel):
    recommended_tier: RemediationTier
    action_name: str = Field(..., min_length=1, max_length=160)
    target_action: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    blast_radius: str = Field(..., min_length=1)
    rollback_plan: str = Field(..., min_length=1)
    cited_runbooks: list[str] = Field(default_factory=list)

    @field_validator("recommended_tier", mode="before")
    @classmethod
    def _normalize_tier(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class RCAAndRemediationPlan(BaseModel):
    """Combined structured output for the RCA & Remediation Planner node."""

    rca: RootCauseAnalysis
    remediation: RemediationRecommendation


class AgentStepTrace(BaseModel):
    node: str
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)


class ModelCallSummary(BaseModel):
    purpose: str
    model_used: str
    fallback_used: bool
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_cost_usd: float = 0.0
    latency_ms: float = 0.0


class InvestigationReport(BaseModel):
    investigation_id: int | None = None
    incident_id: int
    status: str = "completed"
    triage: TriageClassification
    rca: RootCauseAnalysis
    remediation: RemediationRecommendation
    prompt_injection_detected: bool = False
    retrieved_runbooks: list[dict[str, Any]] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    agent_trace: list[AgentStepTrace] = Field(default_factory=list)
    model_calls: list[ModelCallSummary] = Field(default_factory=list)
    created_at: datetime | None = None
