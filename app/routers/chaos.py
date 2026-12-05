import json
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.chaos_state import chaos_manager
from app.db import engine, get_db
from app.models import IncidentEvent
from app.schemas import ChaosStateResponse, ChaosTriggerRequest

router = APIRouter(prefix="/chaos", tags=["chaos"])
DbSession = Annotated[Session, Depends(get_db)]


def _record_event(db: Session, event_type: str, severity: str, message: str, meta: dict) -> None:
    try:
        db.add(
            IncidentEvent(
                event_type=event_type,
                severity=severity,
                message=message,
                metadata_json=json.dumps(meta),
            )
        )
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


@router.get("/state", response_model=ChaosStateResponse)
def get_chaos_state() -> ChaosStateResponse:
    return ChaosStateResponse(**chaos_manager.snapshot())


@router.post("/trigger", status_code=status.HTTP_200_OK)
def trigger_fault(payload: ChaosTriggerRequest, db: DbSession) -> dict[str, object]:
    if payload.fault_type == "error_spike":
        result = chaos_manager.trigger_error_spike(error_rate=payload.error_rate)
    elif payload.fault_type == "slow_query":
        result = chaos_manager.trigger_slow_query(latency_ms=payload.latency_ms)
    elif payload.fault_type == "pool_exhaustion":
        result = chaos_manager.trigger_pool_exhaustion(
            engine=engine, hold_connections=payload.hold_connections
        )
    elif payload.fault_type == "memory_leak":
        result = chaos_manager.trigger_memory_leak(leak_mb=payload.leak_mb)
    else:
        result = chaos_manager.trigger_log_injection(payload=payload.payload)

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
