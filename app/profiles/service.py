"""Snapshots in and out. Each function runs in the caller's session and
commits."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import db_clock
from app.matching import repository as matching_repository
from app.matching.scoring import ProfileSnapshot
from app.profiles import repository
from app.profiles.schemas import ProfileIn


def snapshot_from(body: ProfileIn) -> ProfileSnapshot:
    return ProfileSnapshot(
        target_roles=tuple(_clean(body.target_roles)),
        skills=tuple(_clean(body.skills)),
        location=(body.location or "").strip() or None,
        work_preference=frozenset(p.value for p in body.work_preference),
        followed_domains=frozenset(d.lower() for d in _clean(body.followed_domains)),
        years_experience=body.years_experience,
        excluded_countries=frozenset(body.excluded_countries),
    )


async def put_profile(db: AsyncSession, *, user_id: UUID, body: ProfileIn) -> None:
    snapshot = snapshot_from(body)
    await repository.upsert(db, user_id=user_id, snapshot=snapshot, now=await db_clock(db))
    await db.commit()


async def cache_profile(
    db: AsyncSession, *, user_id: UUID, snapshot: ProfileSnapshot, stored: ProfileSnapshot | None
) -> None:
    """Keeps the copy a query carried, only when it differs: an upsert
    clears matched_at and would rescore the user for nothing."""
    if snapshot != stored:
        await repository.upsert(db, user_id=user_id, snapshot=snapshot, now=await db_clock(db))
        await db.commit()


async def delete_profile(db: AsyncSession, *, user_id: UUID) -> None:
    """Opted out or deleted: the snapshot and everything matched to it, in
    one transaction."""
    await matching_repository.delete_for_user(db, user_id=user_id)
    await repository.remove(db, user_id=user_id)
    await db.commit()


def _clean(values: list[str]) -> list[str]:
    """Trimmed, blanks and repeats dropped, first spelling kept."""
    seen: set[str] = set()
    kept = []
    for value in values:
        text = " ".join(value.split())
        if text and text.lower() not in seen:
            seen.add(text.lower())
            kept.append(text)
    return kept
