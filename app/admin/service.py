from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.schemas import AdminFeed, AdminFeedMatch, AdminStats
from app.matching import repository as matches_repository
from app.opportunities import repository as opportunities_repository
from app.profiles import repository as profiles_repository

logger = logging.getLogger(__name__)

_FEED_LIMIT = 100


async def stats(db: AsyncSession) -> AdminStats:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return AdminStats(
        opted_in_profiles=await profiles_repository.count(db),
        matches_created_today=await matches_repository.count_created_since(db, since=start),
        signals_ingested_today=await opportunities_repository.count_ingested_since(db, since=start),
    )


async def feed(db: AsyncSession, *, user_id: UUID) -> AdminFeed:
    rows = await matches_repository.recent_for_user(db, user_id=user_id, limit=_FEED_LIMIT)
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


async def delete_user(db: AsyncSession, *, user_id: UUID, actor: UUID, reason: str) -> None:
    await profiles_repository.remove(db, user_id=user_id)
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
