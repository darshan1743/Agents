from datetime import datetime
from typing import Literal, get_args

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


FaultType = Literal[
    "error_spike",
    "slow_query",
    "pool_exhaustion",
    "memory_leak",
    "log_injection",
    "cpu_spike",
    "dependency_timeout",
    "slow_db",
    "db_lock_contention",
    "disk_fill",
    "rate_limit_storm",
    "cache_stampede",
    "bad_deploy_config",
]

FAULT_TYPES: tuple[str, ...] = get_args(FaultType)


class ChaosTriggerRequest(BaseModel):
    fault_type: FaultType
    error_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    latency_ms: int = Field(default=2500, ge=50, le=30_000)
    hold_connections: int = Field(default=8, ge=1, le=50)
    leak_mb: int = Field(default=32, ge=1, le=512)
    payload: str | None = None
    # Incident Lab parameters (all bounded)
    duration_seconds: int = Field(default=15, ge=1, le=120)
    threads: int = Field(default=2, ge=1, le=4)
    fill_mb: int = Field(default=64, ge=1, le=256)
    rate: float | None = Field(default=None, ge=0.0, le=1.0)
    timeout_ms: int = Field(default=1500, ge=10, le=30_000)
    lock_wait_ms: int = Field(default=2000, ge=10, le=30_000)
    retry_after_seconds: int = Field(default=5, ge=1, le=300)
    dependency: Literal["payment-gateway", "inventory-service"] = "payment-gateway"


class ChaosStateResponse(BaseModel):
    active_faults: dict[str, dict[str, object]]
    held_connections: int
    leaked_mb_approx: int
    cpu_burn_threads: int = 0
    disk_fill_mb: float = 0.0


class TrafficRequest(BaseModel):
    requests: int = Field(default=30, ge=1, le=200)
    concurrency: int = Field(default=5, ge=1, le=25)
    path: Literal["/api/v1/orders", "mixed", "/healthz", "/readyz"] = "/api/v1/orders"
    method: Literal["GET", "POST"] = "POST"
    max_seconds: float = Field(default=60.0, ge=1.0, le=120.0)


class TrafficResponse(BaseModel):
    requested: int
    completed: int
    skipped: int
    status_counts: dict[str, int]
    p50_ms: float
    p95_ms: float
    max_ms: float
    duration_seconds: float
    errors: list[str]
