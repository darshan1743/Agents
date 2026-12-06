from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from aiops.db import AIOpsBase


def utcnow() -> datetime:
    return datetime.now(UTC)


class KnowledgeChunk(AIOpsBase):
    """Indexed runbook/postmortem chunk stored in Postgres with local dense embeddings."""

    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chunk_id: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    doc_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False, default="runbook", index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    section_heading: Mapped[str] = mapped_column(String(255), nullable=False)
    service: Mapped[str] = mapped_column(String(120), nullable=False, default="all", index=True)
    component: Mapped[str] = mapped_column(
        String(120), nullable=False, default="general", index=True
    )
    severity: Mapped[str] = mapped_column(String(40), nullable=False, default="medium")
    tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_json: Mapped[str] = mapped_column(Text, nullable=False)
    source_path: Mapped[str] = mapped_column(String(500), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class Incident(AIOpsBase):
    """Deduplicated live incident created by the native Alert Watcher."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fingerprint: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    alert_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="open", index=True)
    service: Mapped[str] = mapped_column(
        String(120), nullable=False, default="aiops-target-service"
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LLMUsageLog(AIOpsBase):
    """Audit and unit-economics log for every LLM call through the gateway."""

    __tablename__ = "llm_usage_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    purpose: Mapped[str] = mapped_column(String(100), nullable=False)
    model_requested: Mapped[str] = mapped_column(String(120), nullable=False)
    model_used: Mapped[str] = mapped_column(String(120), nullable=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )


class IncidentInvestigation(AIOpsBase):
    """Persisted multi-agent LangGraph investigation report for an incident."""

    __tablename__ = "incident_investigations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed", index=True)
    root_cause_summary: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    recommended_tier: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    triage_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    rca_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    remediation_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    agent_trace_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )


class RemediationAction(AIOpsBase):
    """Persisted Stage 4 policy-gated remediation & HITL approval workflow record."""

    __tablename__ = "remediation_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    investigation_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    thread_id: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    action_name: Mapped[str] = mapped_column(String(160), nullable=False)
    resolved_action: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    resolved_tier: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="pending_approval", index=True
    )
    policy_decision_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    execution_result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    verification_result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    reviewer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
