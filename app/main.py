import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.chaos_state import DownstreamTimeoutError, RateLimitedError
from app.config import get_settings
from app.db import check_db_connection, init_db
from app.logging_config import configure_logging
from app.metrics import (
    HTTP_ERRORS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
)
from app.routers import chaos, health, lab, orders

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(log_level=settings.log_level, log_file=settings.log_file)
    ok, err = check_db_connection()
    if ok:
        init_db()
        logger.info("startup_complete", service=settings.app_name, database="connected")
    else:
        logger.error("startup_db_unreachable", service=settings.app_name, error=err)
    yield
    logger.info("shutdown_complete", service=settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AIOps Frontier Target Service",
        version="0.1.0",
        description=(
            "Phase 1 target Python FastAPI microservice backed by local PostgreSQL, "
            "with native JSON logging, Prometheus metrics, and chaos fault injection."
        ),
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def observability_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001
            duration = time.perf_counter() - start
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=request.method, path=request.url.path
            ).observe(duration)
            HTTP_REQUESTS_TOTAL.labels(
                method=request.method, path=request.url.path, status_code="500"
            ).inc()
            HTTP_ERRORS_TOTAL.labels(
                method=request.method,
                path=request.url.path,
                error_type=type(exc).__name__,
            ).inc()
            logger.exception(
                "unhandled_request_exception",
                duration_ms=round(duration * 1000, 2),
                error_type=type(exc).__name__,
            )
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "Internal server error",
                    "error_type": type(exc).__name__,
                    "request_id": request_id,
                },
                headers={"X-Request-ID": request_id},
            )

        duration = time.perf_counter() - start
        status_code = str(response.status_code)
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method, path=request.url.path
        ).observe(duration)
        HTTP_REQUESTS_TOTAL.labels(
            method=request.method, path=request.url.path, status_code=status_code
        ).inc()
        if response.status_code >= 500:
            HTTP_ERRORS_TOTAL.labels(
                method=request.method,
                path=request.url.path,
                error_type=f"HTTP_{response.status_code}",
            ).inc()

        logger.info(
            "http_request_completed",
            status_code=response.status_code,
            duration_ms=round(duration * 1000, 2),
        )
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(DownstreamTimeoutError)
    async def downstream_timeout_handler(request: Request, exc: DownstreamTimeoutError):
        logger.error(
            "downstream_timeout",
            dependency=exc.dependency,
            timeout_ms=exc.timeout_ms,
            error_type="DownstreamTimeoutError",
            error=str(exc),
        )
        return JSONResponse(
            status_code=504,
            content={
                "detail": str(exc),
                "error_type": "DownstreamTimeoutError",
                "dependency": exc.dependency,
            },
        )

    @app.exception_handler(RateLimitedError)
    async def rate_limited_handler(request: Request, exc: RateLimitedError):
        logger.warning(
            "request_rate_limited",
            reason=exc.reason,
            retry_after_seconds=exc.retry_after_seconds,
            error_type="RateLimitedError",
        )
        return JSONResponse(
            status_code=429,
            content={
                "detail": str(exc),
                "error_type": "RateLimitedError",
                "reason": exc.reason,
            },
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    app.include_router(health.router)
    app.include_router(orders.router)
    if settings.chaos_enabled:
        app.include_router(chaos.router)
        app.include_router(lab.router)

    return app


app = create_app()
