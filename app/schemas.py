from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

OrderStatus = Literal["pending", "processing", "completed", "failed", "cancelled"]


class OrderCreate(BaseModel):
    customer_email: str = Field(..., min_length=3, max_length=255, examples=["ops@example.com"])
    item_name: str = Field(..., min_length=1, max_length=255, examples=["GPU Compute Pack"])
    quantity: int = Field(default=1, ge=1, le=10_000)
    unit_price_cents: int = Field(..., ge=0, examples=[4999])


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


class OrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_email: str
    item_name: str
    quantity: int
    unit_price_cents: int
    status: str
    created_at: datetime
    updated_at: datetime


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str


class ReadinessResponse(BaseModel):
    status: str
    database: str
    pool: dict[str, int | str]
    active_faults: list[str]
    error: str | None = None


class ChaosTriggerRequest(BaseModel):
    fault_type: Literal[
        "error_spike",
        "slow_query",
        "pool_exhaustion",
        "memory_leak",
        "log_injection",
    ]
    error_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    latency_ms: int = Field(default=2500, ge=50, le=30_000)
    hold_connections: int = Field(default=8, ge=1, le=50)
    leak_mb: int = Field(default=32, ge=1, le=512)
    payload: str | None = None


class ChaosStateResponse(BaseModel):
    active_faults: dict[str, dict[str, object]]
    held_connections: int
    leaked_mb_approx: int
