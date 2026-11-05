"""Ratings and nothing else. Every query filters by user_id: that filter is
the authorization boundary."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ratings.models import Rating
from app.ratings.schemas import RatingIn


async def replace(db: AsyncSession, *, user_id: UUID, ratings: list[RatingIn]) -> None:
    """The user's ratings become exactly `ratings`; does not commit."""
    await db.execute(delete(Rating).where(Rating.user_id == user_id))
    if ratings:
        await db.execute(
            insert(Rating),
            [{**rating.model_dump(), "user_id": user_id} for rating in ratings],
        )


async def for_user(db: AsyncSession, *, user_id: UUID) -> list[Rating]:
    result = await db.execute(select(Rating).where(Rating.user_id == user_id))
    return list(result.scalars().all())
