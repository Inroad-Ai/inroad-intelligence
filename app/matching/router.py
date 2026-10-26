from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security.dependencies import caller_for
from app.core.security.service_auth import ServiceCaller, ServiceScope
from app.matching import service
from app.matching.constants import MAX_PAGE_SIZE
from app.matching.schemas import FeedbackIn, MatchPage

router = APIRouter(prefix="/v1", tags=["matching"])

_reader = caller_for(ServiceScope.MATCHES_READ)
_feedback_writer = caller_for(ServiceScope.FEEDBACK_WRITE)


@router.get("/matches", response_model=MatchPage)
async def list_matches(
    cursor: str | None = Query(None, max_length=512),
    limit: int = Query(100, ge=1, le=MAX_PAGE_SIZE),
    caller: ServiceCaller = Depends(_reader),
    db: AsyncSession = Depends(get_db),
) -> MatchPage:
    """New matches across users, oldest first, after `cursor`."""
    return await service.list_matches(db, cursor=cursor, limit=limit)


@router.post("/feedback", status_code=204)
async def record_feedback(
    body: FeedbackIn,
    caller: ServiceCaller = Depends(_feedback_writer),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await service.record_feedback(db, body)
    return Response(status_code=204)
