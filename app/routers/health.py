import shutil
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.chaos_state import chaos_manager
from app.config import get_settings
from app.db import check_db_connection, get_pool_stats
from app.metrics import (
    CHAOS_DISK_BYTES,
    DB_POOL_CHECKED_OUT,
    DISK_FREE_RATIO,
    PROCESS_CPU_BUSY,
)
from app.schemas import HealthResponse, ReadinessResponse

router = APIRouter(tags=["observability"])

_cpu_lock = threading.Lock()
_cpu_last: dict[str, float] = {"wall": time.monotonic(), "cpu": time.process_time(), "busy": 0.0}


def sample_cpu_busy() -> float:
    """Process CPU seconds per wall second since the previous sample (≈1.0 = one core busy)."""
    with _cpu_lock:
        now_wall, now_cpu = time.monotonic(), time.process_time()
        d_wall = now_wall - _cpu_last["wall"]
        d_cpu = now_cpu - _cpu_last["cpu"]
        if d_wall < 0.2:
            # Too short a window for a meaningful ratio; keep the previous value.
            return _cpu_last["busy"]
        busy = max(0.0, d_cpu / d_wall)
        _cpu_last.update(wall=now_wall, cpu=now_cpu, busy=busy)
    PROCESS_CPU_BUSY.set(round(busy, 4))
    return busy


def refresh_resource_gauges() -> None:
    sample_cpu_busy()
    disk_dir = Path(chaos_manager.disk_dir)
    probe = disk_dir if disk_dir.exists() else Path(get_settings().log_file or ".").parent
    try:
        usage = shutil.disk_usage(probe if probe.exists() else Path("."))
        DISK_FREE_RATIO.set(round(usage.free / max(usage.total, 1), 4))
    except OSError:
        pass
    CHAOS_DISK_BYTES.set(chaos_manager.snapshot()["disk_fill_mb"] * 1024 * 1024)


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
    refresh_resource_gauges()
    pool_stats = get_pool_stats()
    if isinstance(pool_stats.get("checkedout"), int):
        DB_POOL_CHECKED_OUT.set(pool_stats["checkedout"])
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
