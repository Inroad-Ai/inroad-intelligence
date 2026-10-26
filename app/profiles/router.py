"""Every route is A-03 authenticated for its own scope; the user id names
whose data it is and is trusted only from an authenticated inroad-api."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security.dependencies import caller_for
from app.core.security.service_auth import ServiceCaller, ServiceScope
from app.profiles import service
from app.profiles.schemas import ProfileIn

router = APIRouter(prefix="/v1/profiles", tags=["profiles"])

_caller = caller_for(ServiceScope.PROFILES_WRITE)


@router.put("/{user_id}", status_code=204)
async def put_profile(
    user_id: UUID,
    body: ProfileIn,
    caller: ServiceCaller = Depends(_caller),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Opted in, with this snapshot."""
    await service.put_profile(db, user_id=user_id, body=body)
    return Response(status_code=204)


@router.delete("/{user_id}", status_code=204)
async def delete_profile(
    user_id: UUID,
    caller: ServiceCaller = Depends(_caller),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Opted out or deleted: the snapshot, matches and feedback go."""
    await service.delete_profile(db, user_id=user_id)
    return Response(status_code=204)
