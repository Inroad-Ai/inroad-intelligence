"""Opted-in users' snapshots. Every query that names a user filters by
user_id: that filter is the authorization boundary. all_profiles and
needing_backfill are the scorer's deliberate cross-user reads."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.matching.scoring import ProfileSnapshot
from app.profiles.models import Profile


async def upsert(
    db: AsyncSession, *, user_id: UUID, snapshot: ProfileSnapshot, now: datetime
) -> None:
    """A new or changed snapshot is scored against recent opportunities on
    the next run (matched_at cleared)."""
    values = {
        "target_roles": list(snapshot.target_roles),
        "skills": list(snapshot.skills),
        "location": snapshot.location,
        "work_preference": sorted(snapshot.work_preference),
        "followed_domains": sorted(snapshot.followed_domains),
        "years_experience": snapshot.years_experience,
        "excluded_countries": sorted(snapshot.excluded_countries),
        "updated_at": now,
        "matched_at": None,
    }
    await db.execute(
        insert(Profile)
        .values(user_id=user_id, **values)
        .on_conflict_do_update(index_elements=[Profile.user_id], set_=values)
    )


async def remove(db: AsyncSession, *, user_id: UUID) -> None:
    await db.execute(delete(Profile).where(Profile.user_id == user_id))


async def get(db: AsyncSession, *, user_id: UUID) -> Profile | None:
    return (
        await db.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalar_one_or_none()


async def all_profiles(db: AsyncSession) -> Sequence[Profile]:
    return (await db.execute(select(Profile).order_by(Profile.user_id))).scalars().all()


async def count(db: AsyncSession) -> int:
    return int(await db.scalar(select(func.count()).select_from(Profile)) or 0)


async def needing_backfill(db: AsyncSession) -> Sequence[Profile]:
    query = select(Profile).where(Profile.matched_at.is_(None)).order_by(Profile.user_id)
    return (await db.execute(query)).scalars().all()


async def mark_matched(db: AsyncSession, *, user_id: UUID, at: datetime) -> None:
    await db.execute(update(Profile).where(Profile.user_id == user_id).values(matched_at=at))


def snapshot_of(row: Profile) -> ProfileSnapshot:
    return ProfileSnapshot(
        target_roles=tuple(row.target_roles),
        skills=tuple(row.skills),
        location=row.location,
        work_preference=frozenset(row.work_preference),
        followed_domains=frozenset(row.followed_domains),
        years_experience=row.years_experience,
        excluded_countries=frozenset(row.excluded_countries),
    )
