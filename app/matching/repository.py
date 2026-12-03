"""Matches, feedback and the facts the caps need. Every query that names a
user filters by user_id: that filter is the authorization boundary. page is
the match feed inroad-api reads, a deliberate cross-user read."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.matching.constants import FeedbackAction
from app.matching.models import Feedback, Match
from app.matching.scoring import MatchScore
from app.opportunities.models import Opportunity


async def count_since(db: AsyncSession, *, user_id: UUID, since: datetime) -> int:
    query = select(func.count()).where(Match.user_id == user_id, Match.created_at >= since)
    return int(await db.scalar(query) or 0)


async def domains_since(db: AsyncSession, *, user_id: UUID, since: datetime) -> set[str]:
    query = select(Match.domain).where(Match.user_id == user_id, Match.created_at >= since)
    return set((await db.execute(query)).scalars())


async def dismissed_domains(db: AsyncSession, *, user_id: UUID) -> set[str]:
    query = (
        select(Match.domain)
        .join(Feedback, Feedback.match_id == Match.id)
        .where(
            Match.user_id == user_id,
            Feedback.user_id == user_id,
            Feedback.action == FeedbackAction.DISMISSED.value,
        )
    )
    return set((await db.execute(query)).scalars())


async def matched_signals(db: AsyncSession, *, user_id: UUID) -> set[UUID]:
    query = select(Match.signal_id).where(Match.user_id == user_id)
    return set((await db.execute(query)).scalars())


async def add(
    db: AsyncSession,
    *,
    user_id: UUID,
    signal_id: UUID,
    domain: str,
    match: MatchScore,
    intent: float | None = None,
    evidence: list[dict[str, Any]] | None = None,
) -> UUID | None:
    """None when the user already has this opportunity."""
    statement = (
        insert(Match)
        .values(
            user_id=user_id,
            signal_id=signal_id,
            domain=domain,
            kind=match.kind.value,
            score=match.score,
            reasons=list(match.reasons),
            intent=intent,
            evidence=evidence or [],
        )
        .on_conflict_do_nothing(constraint="matches_user_signal_key")
        .returning(Match.id)
    )
    inserted: UUID | None = await db.scalar(statement)
    return inserted


async def page(
    db: AsyncSession, *, after: tuple[datetime, UUID] | None, limit: int
) -> list[dict[str, Any]]:
    """Matches across users, oldest first, with their opportunity's public
    fields, keyed as MatchOut expects."""
    query = select(
        Match.id.label("match_id"),
        Match.user_id,
        Match.signal_id,
        Match.domain,
        Match.kind,
        Match.score,
        Match.reasons,
        Match.intent,
        Match.evidence,
        Match.created_at,
        Opportunity.signal_type,
        Opportunity.provider,
        Opportunity.title,
        Opportunity.url,
        Opportunity.excerpt,
        Opportunity.event_start,
    ).join(Opportunity, Opportunity.signal_id == Match.signal_id)
    if after is not None:
        query = query.where(tuple_(Match.created_at, Match.id) > tuple_(*after))
    query = query.order_by(Match.created_at, Match.id).limit(limit)
    return [dict(row._mapping) for row in await db.execute(query)]


async def belongs_to(db: AsyncSession, *, match_id: UUID, user_id: UUID) -> bool:
    query = select(Match.id).where(Match.id == match_id, Match.user_id == user_id)
    return await db.scalar(query) is not None


async def record_feedback(
    db: AsyncSession, *, user_id: UUID, match_id: UUID, action: FeedbackAction
) -> None:
    await db.execute(
        insert(Feedback)
        .values(user_id=user_id, match_id=match_id, action=action.value)
        .on_conflict_do_nothing(constraint="feedback_match_action_key")
    )


async def delete_for_user(db: AsyncSession, *, user_id: UUID) -> None:
    """Feedback first: it references the matches."""
    await db.execute(delete(Feedback).where(Feedback.user_id == user_id))
    await db.execute(delete(Match).where(Match.user_id == user_id))


async def recent_for_user(db: AsyncSession, *, user_id: UUID, limit: int) -> Sequence[Match]:
    query = (
        select(Match)
        .where(Match.user_id == user_id)
        .order_by(Match.created_at.desc(), Match.id.desc())
        .limit(limit)
    )
    return (await db.execute(query)).scalars().all()


async def count_created_since(db: AsyncSession, *, since: datetime) -> int:
    """Across users, for admin totals only."""
    query = select(func.count()).select_from(Match).where(Match.created_at >= since)
    return int(await db.scalar(query) or 0)
