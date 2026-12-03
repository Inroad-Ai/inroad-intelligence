"""Ratings in, preferences out. Each write commits in the caller's session."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ratings import repository
from app.ratings.constants import Level, Reason, Verdict
from app.ratings.learning import Learned, Preferences, RatedRole, learn
from app.ratings.models import Rating
from app.ratings.schemas import LearnedOut, PreferencesOut, RatingIn, RatingsIn


async def replace(db: AsyncSession, *, user_id: UUID, body: RatingsIn) -> None:
    """inroad-api sends every rating the user has: a withdrawn rating, a
    reset (an empty list) or a deleted account all arrive the same way.
    The same key twice keeps the newest."""
    newest: dict[str, RatingIn] = {}
    for rating in body.ratings:
        kept = newest.get(rating.rating_key)
        if kept is None or rating.rated_at >= kept.rated_at:
            newest[rating.rating_key] = rating
    await repository.replace(db, user_id=user_id, ratings=list(newest.values()))
    await db.commit()


async def learned(db: AsyncSession, *, user_id: UUID) -> Preferences:
    rows = await repository.for_user(db, user_id=user_id)
    return learn(_rated(row) for row in rows)


async def preferences(db: AsyncSession, *, user_id: UUID) -> PreferencesOut:
    return _out(await learned(db, user_id=user_id))


def _rated(row: Rating) -> RatedRole:
    return RatedRole(
        verdict=Verdict(row.verdict),
        reasons=frozenset(Reason(reason) for reason in row.reasons),
        domain=row.domain,
        family=row.family,
        skills=frozenset(row.skills),
        country=row.country,
        workplace=row.workplace,
        level=Level(row.level) if row.level else None,
    )


def _out(found: Preferences) -> PreferencesOut:
    def items(learned: tuple[Learned, ...]) -> list[LearnedOut]:
        return [LearnedOut(value=item.value, evidence=item.evidence) for item in learned]

    return PreferencesOut(
        avoid_domains=list(found.avoid_domains),
        avoid_skills=items(found.avoid_skills),
        avoid_families=items(found.avoid_families),
        avoid_countries=items(found.avoid_countries),
        avoid_workplaces=items(found.avoid_workplaces),
        prefer_families=items(found.prefer_families),
        prefer_skills=items(found.prefer_skills),
        level_shift=found.level_shift,
        ratings=found.ratings,
        rated_down=found.rated_down,
    )
