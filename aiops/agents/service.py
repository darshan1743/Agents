"""Service orchestrator running LangGraph investigations and persisting results in Postgres."""

import json
from pathlib import Path
from uuid import uuid4

import httpx
import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aiops.agents.graph import build_investigation_graph
from aiops.agents.schemas import (
    AgentStepTrace,
    InvestigationReport,
    ModelCallSummary,
    RemediationRecommendation,
    RootCauseAnalysis,
    TriageClassification,
)
from aiops.config import AIOpsSettings, get_aiops_settings
from aiops.llm.gateway import LLMGateway
from aiops.models import Incident, IncidentInvestigation, KnowledgeChunk
from aiops.rag.embeddings import get_embedder
from aiops.rag.store import HybridKnowledgeStore
from aiops.schemas import InvestigationRead

logger = structlog.get_logger(__name__)


class IncidentNotFoundError(LookupError):
    """Raised when an incident ID does not exist in the database."""


def to_investigation_read(row: IncidentInvestigation) -> InvestigationRead:
    return InvestigationRead(
        id=row.id,
        incident_id=row.incident_id,
        status=row.status,
        root_cause_summary=row.root_cause_summary,
        confidence=row.confidence,
        recommended_tier=row.recommended_tier,
        triage=json.loads(row.triage_json or "{}"),
        rca=json.loads(row.rca_json or "{}"),
        remediation=json.loads(row.remediation_json or "{}"),
        evidence=json.loads(row.evidence_json or "{}"),
        agent_trace=json.loads(row.agent_trace_json or "[]"),
        created_at=row.created_at,
    )


class InvestigationService:
    """Runs the 4-node LangGraph pipeline and persists structured investigation reports."""

    def __init__(
        self,
        *,
        settings: AIOpsSettings | None = None,
        gateway: LLMGateway | None = None,
        store: HybridKnowledgeStore | None = None,
        http_client: httpx.Client | None = None,
        repo_dir: str | Path = ".",
    ) -> None:
        self.settings = settings or get_aiops_settings()
        self.gateway = gateway or LLMGateway(settings=self.settings)
        if store is not None:
            self.store = store
        else:
            embedder = get_embedder(
                backend=self.settings.embedding_backend,
                model_name=self.settings.embedding_model,
            )
            self.store = HybridKnowledgeStore(embedder=embedder)
        self.http_client = http_client
        self.repo_dir = repo_dir

    def _ensure_knowledge_indexed(self, db: Session) -> None:
        chunk_count = db.scalar(select(func.count()).select_from(KnowledgeChunk)) or 0
        kb_dir = Path(self.settings.knowledge_base_dir)
        if chunk_count == 0 and kb_dir.exists():
            self.store.index_directory(db=db, kb_dir=kb_dir)

    def investigate_incident(self, db: Session, incident_id: int) -> InvestigationReport:
        """Execute LangGraph triage + RCA + remediation planning and persist to Postgres."""
        incident = db.get(Incident, incident_id)
        if incident is None:
            raise IncidentNotFoundError(f"Incident {incident_id} not found")

        self._ensure_knowledge_indexed(db)

        incident_payload = {
            "id": incident.id,
            "fingerprint": incident.fingerprint,
            "alert_type": incident.alert_type,
            "severity": incident.severity,
            "status": incident.status,
            "service": incident.service,
            "title": incident.title,
            "summary": incident.summary,
            "evidence": json.loads(incident.evidence_json or "{}"),
            "hit_count": incident.hit_count,
            "first_seen_at": incident.first_seen_at.isoformat() if incident.first_seen_at else None,
            "last_seen_at": incident.last_seen_at.isoformat() if incident.last_seen_at else None,
        }

        compiled_graph = build_investigation_graph(
            db=db,
            settings=self.settings,
            gateway=self.gateway,
            store=self.store,
            http_client=self.http_client,
            repo_dir=self.repo_dir,
        )

        thread_id = f"incident-{incident.id}-{uuid4().hex[:8]}"
        final_state = compiled_graph.invoke(
            {
                "incident_id": incident.id,
                "incident": incident_payload,
                "prompt_injection_detected": False,
                "agent_trace": [],
                "model_calls": [],
            },
            config={"configurable": {"thread_id": thread_id}},
        )

        triage = TriageClassification.model_validate(final_state["triage"])
        rca = RootCauseAnalysis.model_validate(final_state["rca"])
        remediation = RemediationRecommendation.model_validate(final_state["remediation"])
        agent_trace = [AgentStepTrace.model_validate(step) for step in final_state["agent_trace"]]
        model_calls = [ModelCallSummary.model_validate(c) for c in final_state["model_calls"]]
        evidence = final_state.get("evidence", {})
        retrieved_runbooks = final_state.get("retrieved_runbooks", [])
        prompt_injection_detected = bool(final_state.get("prompt_injection_detected", False))

        persisted_evidence = {
            "telemetry": evidence,
            "retrieved_runbooks": [
                {
                    "chunk_id": chunk["chunk_id"],
                    "doc_id": chunk["doc_id"],
                    "title": chunk["title"],
                    "citation": chunk["citation"],
                    "rrf_score": chunk["rrf_score"],
                }
                for chunk in retrieved_runbooks
            ],
            "prompt_injection_detected": prompt_injection_detected,
            "model_calls": [c.model_dump() for c in model_calls],
        }

        investigation = IncidentInvestigation(
            incident_id=incident.id,
            status="completed",
            root_cause_summary=rca.root_cause_summary,
            confidence=rca.confidence,
            recommended_tier=remediation.recommended_tier,
            triage_json=triage.model_dump_json(),
            rca_json=rca.model_dump_json(),
            remediation_json=remediation.model_dump_json(),
            evidence_json=json.dumps(persisted_evidence, default=str),
            agent_trace_json=json.dumps([step.model_dump() for step in agent_trace]),
        )
        db.add(investigation)

        incident.status = (
            "awaiting_approval"
            if remediation.recommended_tier == "tier2_hitl_approval"
            else "investigating"
        )
        db.commit()
        db.refresh(investigation)

        logger.info(
            "incident_investigation_completed",
            incident_id=incident.id,
            investigation_id=investigation.id,
            recommended_tier=remediation.recommended_tier,
            confidence=rca.confidence,
            prompt_injection_detected=prompt_injection_detected,
        )

        return InvestigationReport(
            investigation_id=investigation.id,
            incident_id=incident.id,
            status=investigation.status,
            triage=triage,
            rca=rca,
            remediation=remediation,
            prompt_injection_detected=prompt_injection_detected,
            retrieved_runbooks=retrieved_runbooks,
            evidence=evidence,
            agent_trace=agent_trace,
            model_calls=model_calls,
            created_at=investigation.created_at,
        )

    def list_investigations(self, db: Session, incident_id: int) -> list[InvestigationRead]:
        incident = db.get(Incident, incident_id)
        if incident is None:
            raise IncidentNotFoundError(f"Incident {incident_id} not found")

        stmt = (
            select(IncidentInvestigation)
            .where(IncidentInvestigation.incident_id == incident_id)
            .order_by(IncidentInvestigation.created_at.desc(), IncidentInvestigation.id.desc())
        )
        rows = list(db.scalars(stmt).all())
        return [to_investigation_read(row) for row in rows]
