"""Admin routes under /admin/v1. Only inroad-admin may call them, each with its
own scope. They return counts, times and job states, never a user's data."""

from __future__ import annotations

from arq import ArqRedis
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin_panel import service
from app.admin_panel.queue import get_redis
from app.admin_panel.schemas import FeedOut, JobsOut, RebuildOut, StatusOut
from app.core.database import get_db
from app.core.security.service_auth import ServiceCaller, ServiceScope, require_service_caller

router = APIRouter(prefix="/admin/v1", tags=["admin"])

# Fixed, not INTELLIGENCE_CALLERS: a caller of /v1 is never an admin.
_CALLERS = ("inroad-admin",)
_reader = require_service_caller(ServiceScope.ADMIN_READ, lambda: _CALLERS)
_writer = require_service_caller(ServiceScope.ADMIN_WRITE, lambda: _CALLERS)


@router.get("/status", response_model=StatusOut)
async def status(
    caller: ServiceCaller = Depends(_reader), redis: ArqRedis = Depends(get_redis)
) -> StatusOut:
    return await service.status(redis)


@router.get("/feed", response_model=FeedOut)
async def feed(
    caller: ServiceCaller = Depends(_reader),
    db: AsyncSession = Depends(get_db),
    redis: ArqRedis = Depends(get_redis),
) -> FeedOut:
    return await service.feed(db, redis)


@router.get("/jobs", response_model=JobsOut)
async def jobs(
    caller: ServiceCaller = Depends(_reader), redis: ArqRedis = Depends(get_redis)
) -> JobsOut:
    """The latest build only: earlier runs are not kept."""
    return await service.jobs(redis)


@router.post("/feed/rebuild", response_model=RebuildOut, status_code=202)
async def rebuild(
    caller: ServiceCaller = Depends(_writer), redis: ArqRedis = Depends(get_redis)
) -> RebuildOut:
    """Queues a feed build now, unless one is already queued or running."""
    return RebuildOut(state=await service.rebuild(redis))
