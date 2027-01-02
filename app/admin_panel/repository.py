"""Read-only totals over every `intel` table the admin panel shows. A
deliberate read across features and users: counts and times only."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.matching.models import Feedback, Match
from app.opportunities.models import FeedCursor, Opportunity
from app.profiles.models import Profile

MAX_SIGNAL_TYPES = 20


async def counts(db: AsyncSession) -> dict[str, Any]:
    def total(model: Any) -> Any:
        return select(func.count()).select_from(model).scalar_subquery()

    def newest(column: Any) -> Any:
        return select(func.max(column)).scalar_subquery()

    current = select(func.count()).where(Opportunity.is_current).scalar_subquery()
    row = await db.execute(
        select(
            total(Opportunity).label("opportunities"),
            current.label("current"),
            newest(Opportunity.observed_at).label("newest_observed"),
            newest(Opportunity.ingested_at).label("last_ingested"),
            total(Match).label("matches"),
            newest(Match.created_at).label("last_match"),
            total(Profile).label("profiles"),
            newest(Profile.matched_at).label("last_profile_match"),
            total(Feedback).label("feedback"),
        )
    )
    return dict(row.mappings().one())


async def cursors(db: AsyncSession) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(FeedCursor.name, FeedCursor.position_at, FeedCursor.updated_at).order_by(
            FeedCursor.name
        )
    )
    return [dict(row) for row in rows.mappings()]


async def by_signal_type(db: AsyncSession) -> list[dict[str, Any]]:
    """The most common signal types, largest first."""
    n = func.count().label("n")
    rows = await db.execute(
        select(Opportunity.signal_type, n, func.max(Opportunity.ingested_at).label("last_at"))
        .group_by(Opportunity.signal_type)
        .order_by(n.desc(), Opportunity.signal_type)
        .limit(MAX_SIGNAL_TYPES)
    )
    return [dict(row) for row in rows.mappings()]
