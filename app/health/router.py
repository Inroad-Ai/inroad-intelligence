from __future__ import annotations

from contextlib import suppress

from arq.constants import health_check_key_suffix
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.database import ping_database
from app.core.redis import get_redis_pool
from app.core.settings import settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready() -> JSONResponse:
    postgres = redis = worker = False
    with suppress(Exception):
        postgres = await ping_database()
    with suppress(Exception):
        pool = get_redis_pool()
        redis = bool(await pool.ping())
        worker = await pool.exists(f"{settings.arq_queue_name}{health_check_key_suffix}") > 0
    body = {
        "status": "ok" if postgres and redis and worker else "unavailable",
        "dependencies": {"postgres": postgres, "redis": redis, "worker": worker},
    }
    return JSONResponse(status_code=200 if body["status"] == "ok" else 503, content=body)
