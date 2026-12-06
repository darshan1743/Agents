import asyncio
import json
import time
from typing import Annotated, Any

import httpx
import numpy as np
import structlog
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.chaos_state import chaos_manager
from app.db import engine, get_db
from app.models import IncidentEvent
from app.schemas import ChaosStateResponse, ChaosTriggerRequest, TrafficRequest, TrafficResponse

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/chaos", tags=["chaos"])
DbSession = Annotated[Session, Depends(get_db)]


def _record_event(db: Session, event_type: str, severity: str, message: str, meta: dict) -> None:
    try:
        db.add(
            IncidentEvent(
                event_type=event_type,
                severity=severity,
                message=message,
                metadata_json=json.dumps(meta, default=str),
            )
        )
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


def _rate(payload: ChaosTriggerRequest, default: float) -> float:
    return payload.rate if payload.rate is not None else default


def _dispatch(payload: ChaosTriggerRequest) -> dict[str, Any]:
    ft = payload.fault_type
    if ft == "error_spike":
        return chaos_manager.trigger_error_spike(error_rate=payload.error_rate)
    if ft == "slow_query":
        return chaos_manager.trigger_slow_query(latency_ms=payload.latency_ms)
    if ft == "pool_exhaustion":
        return chaos_manager.trigger_pool_exhaustion(
            engine=engine, hold_connections=payload.hold_connections
        )
    if ft == "memory_leak":
        return chaos_manager.trigger_memory_leak(leak_mb=payload.leak_mb)
    if ft == "log_injection":
        return chaos_manager.trigger_log_injection(payload=payload.payload)
    if ft == "cpu_spike":
        return chaos_manager.trigger_cpu_spike(
            duration_seconds=payload.duration_seconds, threads=payload.threads
        )
    if ft == "dependency_timeout":
        return chaos_manager.trigger_dependency_timeout(
            timeout_ms=payload.timeout_ms,
            rate=_rate(payload, 1.0),
            dependency=payload.dependency,
        )
    if ft == "slow_db":
        return chaos_manager.trigger_slow_db(latency_ms=payload.latency_ms)
    if ft == "db_lock_contention":
        return chaos_manager.trigger_db_lock_contention(
            engine=engine,
            duration_seconds=payload.duration_seconds,
            lock_wait_ms=payload.lock_wait_ms,
        )
    if ft == "disk_fill":
        return chaos_manager.trigger_disk_fill(fill_mb=payload.fill_mb)
    if ft == "rate_limit_storm":
        return chaos_manager.trigger_rate_limit_storm(
            rate=_rate(payload, 0.5), retry_after_seconds=payload.retry_after_seconds
        )
    if ft == "cache_stampede":
        return chaos_manager.trigger_cache_stampede(
            rate=_rate(payload, 0.3),
            latency_ms=min(payload.latency_ms, 5000),
            retry_after_seconds=payload.retry_after_seconds,
        )
    # bad_deploy_config
    return chaos_manager.trigger_bad_deploy_config(rate=_rate(payload, 1.0))


@router.get("/state", response_model=ChaosStateResponse)
def get_chaos_state() -> ChaosStateResponse:
    return ChaosStateResponse(**chaos_manager.snapshot())


@router.post("/trigger", status_code=status.HTTP_200_OK)
def trigger_fault(payload: ChaosTriggerRequest, db: DbSession) -> dict[str, object]:
    result = _dispatch(payload)
    _record_event(
        db=db,
        event_type=f"chaos.{payload.fault_type}",
        severity="warning",
        message=f"Triggered chaos fault: {payload.fault_type}",
        meta=result,
    )
    return {"status": "triggered", "fault_type": payload.fault_type, "details": result}


@router.post("/reset", status_code=status.HTTP_200_OK)
def reset_faults(db: DbSession) -> dict[str, object]:
    result = chaos_manager.reset_all()
    _record_event(
        db=db,
        event_type="chaos.reset",
        severity="info",
        message="Cleared all active chaos faults",
        meta=result,
    )
    return {"status": "reset", **result}


def _build_call(spec: TrafficRequest, index: int) -> tuple[str, str, dict[str, Any] | None]:
    order_body = {
        "customer_email": f"loadgen+{index}@example.com",
        "item_name": "Incident Lab Synthetic Item",
        "quantity": 1 + index % 3,
        "unit_price_cents": 1999,
    }
    if spec.path == "mixed":
        if index % 2 == 0:
            return "POST", "/api/v1/orders", order_body
        return "GET", "/api/v1/orders?limit=5", None
    if spec.path == "/api/v1/orders":
        if spec.method == "POST":
            return "POST", "/api/v1/orders", order_body
        return "GET", "/api/v1/orders?limit=5", None
    return "GET", spec.path, None


async def run_traffic(app: Any, spec: TrafficRequest) -> TrafficResponse:
    """Fire bounded synthetic traffic at the service via in-process ASGI transport."""
    deadline = time.monotonic() + spec.max_seconds
    status_counts: dict[str, int] = {}
    latencies: list[float] = []
    errors: list[str] = []
    skipped = 0
    sem = asyncio.Semaphore(spec.concurrency)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)

    async def one(client: httpx.AsyncClient, index: int) -> None:
        nonlocal skipped
        async with sem:
            if time.monotonic() > deadline:
                skipped += 1
                return
            method, path, body = _build_call(spec, index)
            start = time.perf_counter()
            try:
                resp = await client.request(
                    method,
                    path,
                    json=body,
                    headers={"X-Load-Generator": "incident-lab"},
                )
                code = str(resp.status_code)
            except Exception as exc:  # noqa: BLE001
                code = "client_error"
                if len(errors) < 10:
                    errors.append(f"{type(exc).__name__}: {exc}"[:300])
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            status_counts[code] = status_counts.get(code, 0) + 1
            latencies.append(elapsed_ms)

    started = time.perf_counter()
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://inprocess",
        timeout=min(spec.max_seconds, 30.0),
    ) as client:
        await asyncio.gather(*(one(client, i) for i in range(spec.requests)))
    duration = time.perf_counter() - started

    arr = np.array(latencies) if latencies else np.array([0.0])
    result = TrafficResponse(
        requested=spec.requests,
        completed=len(latencies),
        skipped=skipped,
        status_counts=dict(sorted(status_counts.items())),
        p50_ms=round(float(np.percentile(arr, 50)), 2),
        p95_ms=round(float(np.percentile(arr, 95)), 2),
        max_ms=round(float(arr.max()), 2),
        duration_seconds=round(duration, 3),
        errors=errors,
    )
    logger.info(
        "synthetic_traffic_completed",
        requested=result.requested,
        completed=result.completed,
        status_counts=result.status_counts,
        p95_ms=result.p95_ms,
    )
    return result


@router.post("/traffic", response_model=TrafficResponse)
async def generate_traffic(spec: TrafficRequest, request: Request) -> TrafficResponse:
    """Generate bounded synthetic order traffic (<=200 requests) so faults emit real signals."""
    return await run_traffic(request.app, spec)
