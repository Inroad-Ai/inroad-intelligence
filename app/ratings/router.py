"""Every route is A-03 authenticated for its own scope; the user id names
whose ratings they are and is trusted only from an authenticated inroad-api."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security.dependencies import caller_for
from app.core.security.service_auth import ServiceCaller, ServiceScope
from app.ratings import service
from app.ratings.schemas import PreferencesOut, RatingsIn

router = APIRouter(prefix="/v1", tags=["ratings"])

_writer = caller_for(ServiceScope.RATINGS_WRITE)
_reader = caller_for(ServiceScope.PREFERENCES_READ)


@router.put("/ratings/{user_id}", status_code=204)
async def put_ratings(
    user_id: UUID,
    body: RatingsIn,
    caller: ServiceCaller = Depends(_writer),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Replaces the user's ratings; an empty list forgets everything learned."""
    await service.replace(db, user_id=user_id, body=body)
    return Response(status_code=204)


@router.get("/preferences/{user_id}", response_model=PreferencesOut)
async def get_preferences(
    user_id: UUID,
    caller: ServiceCaller = Depends(_reader),
    db: AsyncSession = Depends(get_db),
) -> PreferencesOut:
    return await service.preferences(db, user_id=user_id)
