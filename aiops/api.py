import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated

import structlog
from fastapi import Depends, FastAPI, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aiops.agents.schemas import InvestigationReport
from aiops.agents.service import IncidentNotFoundError, InvestigationService
from aiops.config import get_aiops_settings
from aiops.db import AIOpsSessionLocal, check_aiops_db, get_aiops_db, init_aiops_db
from aiops.llm.gateway import LLMGateway
from aiops.models import Incident, KnowledgeChunk, LLMUsageLog
from aiops.rag.factory import get_knowledge_store
from aiops.rag.store import BaseKnowledgeStore, IndexSummary, RetrievedChunk
from aiops.schemas import IncidentRead, InvestigationRead, LLMStatusResponse, RagSearchRequest
from aiops.watcher.service import AlertWatcher, PollReport
from app.logging_config import configure_logging

logger = structlog.get_logger(__name__)
AIOpsDb = Annotated[Session, Depends(get_aiops_db)]


def _get_rag_store() -> BaseKnowledgeStore:
    return get_knowledge_store(get_aiops_settings())


def _to_incident_read(row: Incident) -> IncidentRead:
    return IncidentRead(
        id=row.id,
        fingerprint=row.fingerprint,
        alert_type=row.alert_type,
        severity=row.severity,
        status=row.status,
        service=row.service,
        title=row.title,
        summary=row.summary,
        evidence=json.loads(row.evidence_json or "{}"),
        hit_count=row.hit_count,
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
        resolved_at=row.resolved_at,
    )


async def _watcher_loop() -> None:
    settings = get_aiops_settings()
    watcher = AlertWatcher(settings=settings)
    while True:
        try:
            with AIOpsSessionLocal() as db:
                watcher.poll_once(db=db)
        except Exception as exc:  # noqa: BLE001
            logger.warning("watcher_loop_error", error=str(exc))
        await asyncio.sleep(max(settings.watcher_interval_seconds, 2))


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_aiops_settings()
    configure_logging(log_level=settings.log_level, log_file=None)
    ok, err = check_aiops_db()
    watcher_task: asyncio.Task[None] | None = None

    if ok:
        init_aiops_db()
        # Seed RAG knowledge base automatically if table is empty
        with AIOpsSessionLocal() as db:
            chunk_count = db.scalar(select(func.count()).select_from(KnowledgeChunk)) or 0
            kb_dir = Path(settings.knowledge_base_dir)
            if chunk_count == 0 and kb_dir.exists():
                summary = _get_rag_store().index_directory(db=db, kb_dir=kb_dir)
                logger.info("rag_auto_indexed", **summary.model_dump())
        if settings.watcher_enabled:
            watcher_task = asyncio.create_task(_watcher_loop())
        logger.info(
            "aiops_startup_complete",
            watcher_enabled=settings.watcher_enabled,
            rag_backend=settings.rag_backend,
        )
    else:
        logger.error("aiops_startup_db_unreachable", error=err)

    try:
        yield
    finally:
        if watcher_task is not None:
            watcher_task.cancel()
            with suppress(asyncio.CancelledError):
                await watcher_task
        logger.info("aiops_shutdown_complete")


def create_aiops_app() -> FastAPI:
    app = FastAPI(
        title="AIOps Frontier Control Plane",
        version="0.3.0",
        description=(
            "Zero-Docker AIOps Control Plane: Postgres Hybrid RAG, Native Alert Watcher, "
            "LangGraph Multi-Agent Incident Triage & RCA, and Multi-Provider DeepSeek/Gemini "
            "LLM Gateway."
        ),
        lifespan=lifespan,
    )

    @app.get("/healthz", tags=["observability"])
    def healthz() -> dict[str, object]:
        settings = get_aiops_settings()
        ok, err = check_aiops_db()
        return {
            "status": "ok" if ok else "degraded",
            "service": "aiops-control-plane",
            "database": "connected" if ok else f"unreachable: {err}",
            "rag_backend": settings.rag_backend,
        }

    @app.post("/api/v1/rag/index", response_model=IndexSummary, tags=["rag"])
    def reindex_knowledge_base(db: AIOpsDb) -> IndexSummary:
        settings = get_aiops_settings()
        return _get_rag_store().index_directory(
            db=db, kb_dir=Path(settings.knowledge_base_dir)
        )

    @app.post("/api/v1/rag/search", response_model=list[RetrievedChunk], tags=["rag"])
    def search_knowledge_base(payload: RagSearchRequest, db: AIOpsDb) -> list[RetrievedChunk]:
        return _get_rag_store().hybrid_search(
            db=db,
            query=payload.query,
            top_k=payload.top_k,
            component=payload.component,
            doc_type=payload.doc_type,
            service=payload.service,
        )

    @app.post("/api/v1/watcher/poll", response_model=PollReport, tags=["watcher"])
    def poll_target_now(db: AIOpsDb) -> PollReport:
        watcher = AlertWatcher(settings=get_aiops_settings())
        return watcher.poll_once(db=db)

    @app.get("/api/v1/incidents", response_model=list[IncidentRead], tags=["incidents"])
    def list_incidents(
        db: AIOpsDb,
        incident_status: Annotated[str | None, Query(alias="status")] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[IncidentRead]:
        stmt = select(Incident).order_by(Incident.last_seen_at.desc()).limit(limit)
        if incident_status:
            stmt = stmt.where(Incident.status == incident_status)
        rows = list(db.scalars(stmt).all())
        return [_to_incident_read(r) for r in rows]

    @app.get("/api/v1/incidents/{incident_id}", response_model=IncidentRead, tags=["incidents"])
    def get_incident(incident_id: int, db: AIOpsDb) -> IncidentRead:
        row = db.get(Incident, incident_id)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
            )
        return _to_incident_read(row)

    @app.post(
        "/api/v1/incidents/{incident_id}/investigate",
        response_model=InvestigationReport,
        tags=["agents"],
    )
    def investigate_incident(incident_id: int, db: AIOpsDb) -> InvestigationReport:
        service = InvestigationService(settings=get_aiops_settings())
        try:
            return service.investigate_incident(db=db, incident_id=incident_id)
        except IncidentNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @app.get(
        "/api/v1/incidents/{incident_id}/investigations",
        response_model=list[InvestigationRead],
        tags=["agents"],
    )
    def list_incident_investigations(incident_id: int, db: AIOpsDb) -> list[InvestigationRead]:
        service = InvestigationService(settings=get_aiops_settings())
        try:
            return service.list_investigations(db=db, incident_id=incident_id)
        except IncidentNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
            ) from exc

    @app.get("/api/v1/llm/status", response_model=LLMStatusResponse, tags=["llm"])
    def llm_status(db: AIOpsDb) -> LLMStatusResponse:
        gateway = LLMGateway(settings=get_aiops_settings())
        summary = gateway.status_summary()
        total_calls = db.scalar(select(func.count()).select_from(LLMUsageLog)) or 0
        fallback_calls = (
            db.scalar(
                select(func.count())
                .select_from(LLMUsageLog)
                .where(LLMUsageLog.fallback_used.is_(True))
            )
            or 0
        )
        total_cost = db.scalar(select(func.coalesce(func.sum(LLMUsageLog.total_cost_usd), 0.0)))
        return LLMStatusResponse(
            **summary,
            total_calls=int(total_calls),
            fallback_calls=int(fallback_calls),
            total_cost_usd=round(float(total_cost or 0.0), 6),
        )

    return app


app = create_aiops_app()
