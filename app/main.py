"""FastAPI app wiring. Routes and middleware only - no route logic here."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.admin.router import router as admin_router
from app.core.database import engine
from app.core.errors import AppError, error_body
from app.core.logging import RequestLoggingMiddleware, configure_logging, exception_fields
from app.core.redis import shutdown_redis_pool, startup_redis_pool
from app.core.security.service_auth import install_service_auth
from app.core.security.service_auth_keys import build_binding
from app.core.settings import settings
from app.core.telemetry import capture_exception, init_observability
from app.health.router import router as health_router
from app.matching.router import router as matching_router
from app.profiles.router import router as profiles_router
from app.queries.router import router as queries_router
from app.ratings.router import router as ratings_router

configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    install_service_auth(build_binding(settings.service_auth_trusted_issuers))
    await startup_redis_pool()
    yield
    install_service_auth(None)
    await shutdown_redis_pool()
    await engine.dispose()


def create_app() -> FastAPI:
    init_observability()
    app = FastAPI(
        title="Inroad Intelligence",
        description="Scores public opportunities against opted-in users' profiles.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.include_router(health_router)
    app.include_router(admin_router)
    app.include_router(profiles_router)
    app.include_router(matching_router)
    app.include_router(ratings_router)
    app.include_router(queries_router)

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content=error_body(exc.code, exc.message, exc.details)
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(status_code=exc.status_code, content=error_body("http_error", detail))

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Only where each error is, never the input: a profile is user data.
        errors = [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(
            status_code=422,
            content=error_body("validation_error", "Request validation failed", {"errors": errors}),
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_exception", extra={"extra_fields": exception_fields(exc)})
        capture_exception(exc)
        return JSONResponse(
            status_code=500, content=error_body("internal_error", "An unexpected error occurred")
        )

    return app


app = create_app()
