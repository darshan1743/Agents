"""Orchestration service for Stage 4 remediation, HITL interrupt/resume, and Postgres audit."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import structlog
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from aiops.agents.schemas import (
    AgentStepTrace,
    InvestigationReport,
    ModelCallSummary,
    RemediationRecommendation,
    RootCauseAnalysis,
    TriageClassification,
)
from aiops.config import AIOpsSettings, get_aiops_settings
from aiops.guardrails.policy import PolicyEngine
from aiops.models import Incident, IncidentInvestigation, RemediationAction
from aiops.remediation.executor import ActionExecutor
from aiops.remediation.graph import build_remediation_graph, compute_final_status
from aiops.remediation.verifier import PostCheckVerifier
from aiops.schemas import RemediationRead

logger = structlog.get_logger(__name__)

_SHARED_CHECKPOINTER = MemorySaver()


def get_shared_checkpointer() -> MemorySaver:
    """Return the process-wide LangGraph MemorySaver for HITL thread continuity."""
    return _SHARED_CHECKPOINTER


class InvestigationNotFoundError(LookupError):
    """Raised when an investigation ID does not exist in the database."""


class RemediationNotFoundError(LookupError):
    """Raised when a remediation action ID does not exist in the database."""


class RemediationStateError(ValueError):
    """Raised when attempting an invalid state transition on a remediation action."""


def investigation_row_to_report(row: IncidentInvestigation) -> InvestigationReport:
    """Reconstruct a strict InvestigationReport from a persisted IncidentInvestigation row."""
    triage = TriageClassification.model_validate(json.loads(row.triage_json or "{}"))
    rca = RootCauseAnalysis.model_validate(json.loads(row.rca_json or "{}"))
    remediation = RemediationRecommendation.model_validate(
        json.loads(row.remediation_json or "{}")
    )
    raw_evidence = json.loads(row.evidence_json or "{}")
    if isinstance(raw_evidence, dict) and "telemetry" in raw_evidence:
        evidence = raw_evidence.get("telemetry") or {}
        prompt_injection_detected = bool(raw_evidence.get("prompt_injection_detected", False))
        retrieved_runbooks = list(raw_evidence.get("retrieved_runbooks", []))
        raw_model_calls = list(raw_evidence.get("model_calls", []))
    else:
        evidence = raw_evidence if isinstance(raw_evidence, dict) else {}
        prompt_injection_detected = bool(
            evidence.get("security", {}).get("prompt_injection_detected", False)
            if isinstance(evidence.get("security"), dict)
            else False
        )
        retrieved_runbooks = []
        raw_model_calls = []

    raw_trace = json.loads(row.agent_trace_json or "[]")
    agent_trace = [AgentStepTrace.model_validate(step) for step in raw_trace]
    model_calls = [ModelCallSummary.model_validate(call) for call in raw_model_calls]

    return InvestigationReport(
        investigation_id=row.id,
        incident_id=row.incident_id,
        status=row.status,
        triage=triage,
        rca=rca,
        remediation=remediation,
        prompt_injection_detected=prompt_injection_detected,
        retrieved_runbooks=retrieved_runbooks,
        evidence=evidence,
        agent_trace=agent_trace,
        model_calls=model_calls,
        created_at=row.created_at,
    )


def _build_interrupt_payload(
    row: RemediationAction,
    investigation: IncidentInvestigation | None,
) -> dict[str, Any] | None:
    if row.status != "pending_approval":
        return None
    policy_decision = json.loads(row.policy_decision_json or "{}")
    remediation_rec = (
        json.loads(investigation.remediation_json or "{}") if investigation is not None else {}
    )
    return {
        "remediation_id": row.id,
        "incident_id": row.incident_id,
        "investigation_id": row.investigation_id,
        "resolved_action": row.resolved_action,
        "resolved_tier": row.resolved_tier,
        "dry_run_preview": policy_decision.get("dry_run_preview", ""),
        "blast_radius": remediation_rec.get("blast_radius", "Unknown"),
        "rollback_plan": remediation_rec.get("rollback_plan", "Unknown"),
    }


def to_remediation_read(
    row: RemediationAction,
    investigation: IncidentInvestigation | None = None,
) -> RemediationRead:
    return RemediationRead(
        id=row.id,
        incident_id=row.incident_id,
        investigation_id=row.investigation_id,
        thread_id=row.thread_id,
        action_name=row.action_name,
        resolved_action=row.resolved_action,
        resolved_tier=row.resolved_tier,
        status=row.status,
        policy_decision=json.loads(row.policy_decision_json or "{}"),
        execution_result=json.loads(row.execution_result_json or "{}"),
        verification_result=json.loads(row.verification_result_json or "{}"),
        interrupt_payload=_build_interrupt_payload(row, investigation),
        reviewer=row.reviewer,
        review_comment=row.review_comment,
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
    )


def _apply_incident_status(
    incident: Incident | None,
    *,
    remediation_status: str,
    resolved_action: str,
    now: datetime,
) -> None:
    if incident is None:
        return
    if remediation_status == "pending_approval":
        incident.status = "awaiting_approval"
    elif remediation_status == "verified_resolved":
        incident.status = "resolved"
        incident.resolved_at = now
    elif remediation_status in {"verification_failed", "escalated"}:
        incident.status = "escalated"
    elif remediation_status == "blocked" or resolved_action == "observe_only":
        # Preserve existing incident status untouched
        return
    elif remediation_status in {"rejected", "executed"} and incident.status == "awaiting_approval":
        incident.status = "investigating"


class RemediationService:
    """Runs the LangGraph remediation workflow with HITL interrupt/resume and Postgres audit."""

    def __init__(
        self,
        *,
        settings: AIOpsSettings | None = None,
        policy_engine: PolicyEngine | None = None,
        executor: ActionExecutor | None = None,
        verifier: PostCheckVerifier | None = None,
        checkpointer: Any | None = None,
    ) -> None:
        self.settings = settings or get_aiops_settings()
        self.policy_engine = policy_engine or PolicyEngine(settings=self.settings)
        self.executor = executor or ActionExecutor(settings=self.settings)
        self.verifier = verifier or PostCheckVerifier(settings=self.settings)
        self.checkpointer = checkpointer if checkpointer is not None else get_shared_checkpointer()

    def start_remediation(
        self,
        db: Session,
        investigation_id: int,
        *,
        force_require_approval: bool = False,
        http_client: httpx.Client | None = None,
    ) -> RemediationRead:
        """Evaluate policy, run/pause the LangGraph remediation workflow, and persist state."""
        investigation = db.get(IncidentInvestigation, investigation_id)
        if investigation is None:
            raise InvestigationNotFoundError(f"Investigation {investigation_id} not found")

        incident = db.get(Incident, investigation.incident_id)
        report = investigation_row_to_report(investigation)

        now = datetime.now(UTC)
        thread_id = f"remediation-{investigation.id}-{uuid4().hex[:8]}"
        row = RemediationAction(
            incident_id=investigation.incident_id,
            investigation_id=investigation.id,
            thread_id=thread_id,
            action_name=report.remediation.action_name,
            resolved_action="pending",
            resolved_tier=report.remediation.recommended_tier,
            status="pending_approval",
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        db.flush()

        compiled = build_remediation_graph(
            settings=self.settings,
            policy_engine=self.policy_engine,
            executor=self.executor,
            verifier=self.verifier,
            http_client=http_client,
            checkpointer=self.checkpointer,
        )
        config = {"configurable": {"thread_id": thread_id}}

        result = compiled.invoke(
            {
                "remediation_id": row.id,
                "incident_id": investigation.incident_id,
                "investigation_id": investigation.id,
                "investigation_report": report.model_dump(mode="json"),
                "force_require_approval": force_require_approval,
            },
            config=config,
        )

        snapshot = compiled.get_state(config)
        is_paused = bool(result.get("__interrupt__")) or bool(snapshot.next)

        policy_decision = result.get("policy_decision") or snapshot.values.get(
            "policy_decision", {}
        )
        row.resolved_action = str(policy_decision.get("resolved_action", "blocked"))
        row.resolved_tier = str(policy_decision.get("resolved_tier", "blocked"))
        row.policy_decision_json = json.dumps(policy_decision, default=str)

        finished_at = datetime.now(UTC)
        if is_paused:
            row.status = "pending_approval"
            row.updated_at = finished_at
            _apply_incident_status(
                incident,
                remediation_status="pending_approval",
                resolved_action=row.resolved_action,
                now=finished_at,
            )
        else:
            execution_result = result.get("execution_result", {})
            verification_result = result.get("verification_result", {})
            final_status = str(result.get("final_status", "blocked"))

            row.status = final_status
            row.execution_result_json = json.dumps(execution_result, default=str)
            row.verification_result_json = json.dumps(verification_result, default=str)
            row.updated_at = finished_at
            row.completed_at = finished_at
            _apply_incident_status(
                incident,
                remediation_status=final_status,
                resolved_action=row.resolved_action,
                now=finished_at,
            )

        db.commit()
        db.refresh(row)

        logger.info(
            "remediation_started",
            remediation_id=row.id,
            incident_id=row.incident_id,
            investigation_id=row.investigation_id,
            resolved_action=row.resolved_action,
            resolved_tier=row.resolved_tier,
            status=row.status,
            paused_for_hitl=is_paused,
        )
        return to_remediation_read(row, investigation)

    def resume_remediation(
        self,
        db: Session,
        remediation_id: int,
        *,
        approved: bool,
        reviewer: str,
        comment: str = "",
        http_client: httpx.Client | None = None,
    ) -> RemediationRead:
        """Resume a paused HITL remediation via Command(resume=...) or durable fallback."""
        row = db.get(RemediationAction, remediation_id)
        if row is None:
            raise RemediationNotFoundError(f"Remediation {remediation_id} not found")
        if row.status != "pending_approval":
            raise RemediationStateError(
                f"Remediation {remediation_id} is in status '{row.status}', not 'pending_approval'."
            )

        investigation = db.get(IncidentInvestigation, row.investigation_id)
        incident = db.get(Incident, row.incident_id)
        policy_decision = json.loads(row.policy_decision_json or "{}")

        compiled = build_remediation_graph(
            settings=self.settings,
            policy_engine=self.policy_engine,
            executor=self.executor,
            verifier=self.verifier,
            http_client=http_client,
            checkpointer=self.checkpointer,
        )
        config = {"configurable": {"thread_id": row.thread_id}}
        snapshot = compiled.get_state(config)

        if snapshot.next:
            # Normal path: resume live LangGraph interrupt() thread
            final_state = compiled.invoke(
                Command(
                    resume={
                        "approved": approved,
                        "reviewer": reviewer,
                        "comment": comment,
                    }
                ),
                config=config,
            )
            final_status = str(final_state.get("final_status", "rejected"))
            execution_result = final_state.get("execution_result", {})
            verification_result = final_state.get("verification_result", {})
        else:
            # Durable fallback path: process restarted and in-memory checkpointer lost the thread
            logger.info(
                "remediation_resume_durable_fallback",
                remediation_id=row.id,
                thread_id=row.thread_id,
                approved=approved,
            )
            if not approved:
                final_status = "rejected"
                execution_result = {}
                verification_result = {}
            else:
                remediation_rec = (
                    json.loads(investigation.remediation_json or "{}")
                    if investigation is not None
                    else {}
                )
                exec_obj = self.executor.execute(
                    row.resolved_action,
                    incident_id=row.incident_id,
                    investigation_id=row.investigation_id,
                    target_action=str(remediation_rec.get("target_action", "")),
                    blast_radius=str(remediation_rec.get("blast_radius", "")),
                    rollback_plan=str(remediation_rec.get("rollback_plan", "")),
                    reviewer=reviewer,
                    review_comment=comment,
                    http_client=http_client,
                )
                verif_obj = self.verifier.verify(
                    row.resolved_action,
                    http_client=http_client,
                )
                execution_result = exec_obj.model_dump(mode="json")
                verification_result = verif_obj.model_dump(mode="json")
                final_status = compute_final_status(
                    policy_decision=policy_decision,
                    execution_result=execution_result,
                    verification_result=verification_result,
                )

        now = datetime.now(UTC)
        row.status = final_status
        row.reviewer = reviewer
        row.review_comment = comment
        row.execution_result_json = json.dumps(execution_result, default=str)
        row.verification_result_json = json.dumps(verification_result, default=str)
        row.updated_at = now
        row.completed_at = now

        _apply_incident_status(
            incident,
            remediation_status=final_status,
            resolved_action=row.resolved_action,
            now=now,
        )

        db.commit()
        db.refresh(row)

        logger.info(
            "remediation_resumed",
            remediation_id=row.id,
            incident_id=row.incident_id,
            approved=approved,
            reviewer=reviewer,
            status=row.status,
        )
        return to_remediation_read(row, investigation)

    def list_remediations(
        self,
        db: Session,
        *,
        status: str | None = None,
        incident_id: int | None = None,
        limit: int = 50,
    ) -> list[RemediationRead]:
        stmt = (
            select(RemediationAction)
            .order_by(RemediationAction.created_at.desc(), RemediationAction.id.desc())
            .limit(limit)
        )
        if status:
            stmt = stmt.where(RemediationAction.status == status)
        if incident_id is not None:
            stmt = stmt.where(RemediationAction.incident_id == incident_id)

        rows = list(db.scalars(stmt).all())
        if not rows:
            return []

        inv_ids = {r.investigation_id for r in rows}
        invs = list(
            db.scalars(
                select(IncidentInvestigation).where(IncidentInvestigation.id.in_(inv_ids))
            ).all()
        )
        inv_by_id = {inv.id: inv for inv in invs}
        return [to_remediation_read(r, inv_by_id.get(r.investigation_id)) for r in rows]

    def get_remediation(self, db: Session, remediation_id: int) -> RemediationRead:
        row = db.get(RemediationAction, remediation_id)
        if row is None:
            raise RemediationNotFoundError(f"Remediation {remediation_id} not found")
        investigation = db.get(IncidentInvestigation, row.investigation_id)
        return to_remediation_read(row, investigation)
