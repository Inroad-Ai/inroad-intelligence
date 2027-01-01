from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.schemas import AdminFeed, AdminFeedMatch, AdminStats
from app.matching import service as matching_service
from app.matching.models import Match
from app.opportunities.models import Opportunity
from app.profiles import repository as profiles_repository
from app.profiles.models import Profile

logger = logging.getLogger(__name__)


async def stats(db: AsyncSession) -> AdminStats:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    profiles = int(await db.scalar(select(func.count()).select_from(Profile)) or 0)
    matches = int(
        await db.scalar(select(func.count()).select_from(Match).where(Match.created_at >= start))
        or 0
    )
    signals = int(
        await db.scalar(
            select(func.count()).select_from(Opportunity).where(Opportunity.ingested_at >= start)
        )
        or 0
    )
    return AdminStats(
        opted_in_profiles=profiles, matches_created_today=matches, signals_ingested_today=signals
    )


async def feed(db: AsyncSession, *, user_id: UUID) -> AdminFeed:
    rows = (
        await db.execute(
            select(Match)
            .where(Match.user_id == user_id)
            .order_by(Match.created_at.desc())
            .limit(100)
        )
    ).scalars()
    return AdminFeed(
        user_id=user_id,
        items=[
            AdminFeedMatch(
                match_id=row.id,
                domain=row.domain,
                score=row.score,
                reasons=row.reasons,
                created_at=row.created_at,
            )
            for row in rows
        ],
    )


async def rebuild(db: AsyncSession, *, user_id: UUID, actor: UUID, reason: str) -> bool:
    if not await matching_service.rebuild_for_user(db, user_id=user_id):
        return False
    logger.info(
        "admin.feed_rebuild",
        extra={
            "extra_fields": {
                "user_id": str(user_id),
                "admin_actor": str(actor),
                "admin_reason": reason,
            }
        },
    )
    return True


async def delete_user(db: AsyncSession, *, user_id: UUID, actor: UUID, reason: str) -> None:
    await profiles_repository.remove(db, user_id=user_id)
    from app.matching import repository as matches_repository

    await matches_repository.delete_for_user(db, user_id=user_id)
    await db.commit()
    logger.info(
        "admin.intel_user_deleted",
        extra={
            "extra_fields": {
                "user_id": str(user_id),
                "admin_actor": str(actor),
                "admin_reason": reason,
            }
        },
    )
