"""FastAPI application entrypoint for StreamSight data serving layer."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from services.api import API_VERSION
from services.api.config import ApiSettings, load_api_settings
from services.api.db import ClickHouseClientManager
from services.api.logging_config import configure_logging
from services.api.repositories.demo_repo import DemoTelemetryRepository
from services.api.repositories.telemetry_repo import TelemetryRepository
from services.api.routes import analytics, health, logs, metrics, quality, traces

logger = logging.getLogger(__name__)


def create_app(
    *,
    settings: ApiSettings | None = None,
    db_manager: ClickHouseClientManager | None = None,
    repo: Any | None = None,
) -> FastAPI:
    """Create and configure the StreamSight FastAPI application."""
    app_settings = settings or load_api_settings()
    configure_logging(app_settings.api_log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "Starting StreamSight API v%s (env=%s, mode=%s)",
            API_VERSION,
            app_settings.api_env,
            app_settings.data_source_mode,
        )
        yield
        logger.info("Shutting down StreamSight API")
        if hasattr(app.state, "db") and app.state.db is not None:
            app.state.db.close()

    app = FastAPI(
        title="StreamSight Data Serving API",
        description=(
            "Read-oriented analytics and observability API for StreamSight "
            "(supports local ClickHouse and static public demo snapshot modes)."
        ),
        version=API_VERSION,
        lifespan=lifespan,
    )

    app.state.settings = app_settings
    if repo is not None:
        app.state.db = db_manager
        app.state.repo = repo
    elif app_settings.data_source_mode == "demo":
        app.state.db = None
        app.state.repo = DemoTelemetryRepository(app_settings.demo_data_dir)
    else:
        app.state.db = db_manager or ClickHouseClientManager(app_settings)
        app.state.repo = TelemetryRepository(app.state.db)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.api_cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    # Lightweight per-IP sliding-window rate limiter (excludes /health).
    buckets: dict[str, deque[float]] = defaultdict(deque)
    limit = app_settings.api_rate_limit_per_minute

    @app.middleware("http")
    async def rate_limit_and_log(request: Request, call_next: Any):
        started = time.perf_counter()
        client_ip = request.client.host if request.client else "unknown"
        if request.url.path != "/health":
            now = time.monotonic()
            q = buckets[client_ip]
            while q and now - q[0] > 60.0:
                q.popleft()
            if len(q) >= limit:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please slow down polling."},
                )
            q.append(now)

        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.info(
            "http_request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "client_ip": client_ip,
            },
        )
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.error("Unhandled API error on %s: %s", request.url.path, type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Upstream analytics query failed or database is temporarily unavailable.",
                "error_type": type(exc).__name__,
            },
        )

    app.include_router(health.router)
    app.include_router(analytics.router)
    app.include_router(logs.router)
    app.include_router(metrics.router)
    app.include_router(traces.router)
    app.include_router(quality.router)

    @app.get("/", tags=["meta"])
    def root() -> dict[str, str]:
        return {
            "service": "StreamSight Data Serving API",
            "version": API_VERSION,
            "docs": "/docs",
            "health": "/health",
        }

    return app


app = create_app()
