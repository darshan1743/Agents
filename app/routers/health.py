from fastapi import APIRouter, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.chaos_state import chaos_manager
from app.config import get_settings
from app.db import check_db_connection, get_pool_stats
from app.metrics import DB_POOL_CHECKED_OUT
from app.schemas import HealthResponse, ReadinessResponse

router = APIRouter(tags=["observability"])


@router.get("/healthz", response_model=HealthResponse)
def healthz() -> HealthResponse:
    """Liveness probe — returns 200 as long as the Python process is responsive."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
    )


@router.get("/readyz", response_model=ReadinessResponse)
def readyz(response: Response) -> ReadinessResponse:
    """Readiness probe — verifies live PostgreSQL connectivity and reports pool stats."""
    ok, error = check_db_connection()
    pool_stats = get_pool_stats()
    if isinstance(pool_stats.get("checkedout"), int):
        DB_POOL_CHECKED_OUT.set(pool_stats["checkedout"])

    faults = list(chaos_manager.snapshot()["active_faults"].keys())
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(
            status="degraded",
            database="unreachable",
            pool=pool_stats,
            active_faults=faults,
            error=error,
        )

    return ReadinessResponse(
        status="ready",
        database="connected",
        pool=pool_stats,
        active_faults=faults,
    )


@router.get("/metrics")
def metrics() -> Response:
    """Native Prometheus metrics endpoint (no Docker/exporter sidecar required)."""
    pool_stats = get_pool_stats()
    if isinstance(pool_stats.get("checkedout"), int):
        DB_POOL_CHECKED_OUT.set(pool_stats["checkedout"])
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
