from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin import service
from app.admin.schemas import AdminFeed, AdminStats
from app.core.admin_headers import AdminAttribution, require_admin_attribution
from app.core.database import get_db
from app.core.errors import AppError
from app.core.security.dependencies import admin_caller_for
from app.core.security.service_auth import ServiceScope

router = APIRouter(prefix="/internal/admin", tags=["internal-admin"])
_read = admin_caller_for(ServiceScope.ADMIN_READ)
_write = admin_caller_for(ServiceScope.ADMIN_WRITE)


@router.get("/stats", response_model=AdminStats)
async def stats(_: object = Depends(_read), db: AsyncSession = Depends(get_db)) -> AdminStats:
    return await service.stats(db)


@router.get("/users/{user_id}/feed", response_model=AdminFeed)
async def feed(
    user_id: UUID, _: object = Depends(_read), db: AsyncSession = Depends(get_db)
) -> AdminFeed:
    return await service.feed(db, user_id=user_id)


@router.post("/users/{user_id}/rebuild", status_code=204)
async def rebuild(
    user_id: UUID,
    attribution: AdminAttribution = Depends(require_admin_attribution),
    _: object = Depends(_write),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if not await service.rebuild(
        db, user_id=user_id, actor=attribution.actor_id, reason=attribution.reason
    ):
        raise AppError("admin_profile_not_found", "Profile was not found.", status_code=404)
    return Response(status_code=204)


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(
    user_id: UUID,
    attribution: AdminAttribution = Depends(require_admin_attribution),
    _: object = Depends(_write),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Idempotently remove the profile snapshot, matches, and feedback."""
    await service.delete_user(
        db, user_id=user_id, actor=attribution.actor_id, reason=attribution.reason
    )
    return Response(status_code=204)
