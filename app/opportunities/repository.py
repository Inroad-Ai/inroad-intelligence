"""Public opportunities read from inroad-sourcing's feed, and how far the
feed has been read. No user data."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.matching.scoring import OpportunityText
from app.opportunities.models import FeedCursor, Opportunity

_INSERTED: Any = literal_column("(xmax = 0)").label("inserted")


async def upsert(db: AsyncSession, rows: Iterable[dict[str, Any]]) -> list[UUID]:
    """Store each item once by signal_id, refreshing whether it is current.
    Returns the ids stored for the first time."""
    new: list[UUID] = []
    for row in rows:
        statement = (
            insert(Opportunity)
            .values(**row)
            .on_conflict_do_update(
                index_elements=[Opportunity.signal_id],
                set_={"is_current": row["is_current"]},
            )
            .returning(Opportunity.signal_id, _INSERTED)
        )
        result = (await db.execute(statement)).one()
        if result.inserted:
            new.append(result.signal_id)
    return new


async def by_ids(db: AsyncSession, ids: Sequence[UUID]) -> Sequence[Opportunity]:
    if not ids:
        return []
    query = select(Opportunity).where(Opportunity.signal_id.in_(ids))
    return (await db.execute(query)).scalars().all()


async def recent_current(db: AsyncSession, *, since: datetime) -> Sequence[Opportunity]:
    query = (
        select(Opportunity)
        .where(Opportunity.is_current.is_(True), Opportunity.observed_at >= since)
        .order_by(Opportunity.observed_at, Opportunity.signal_id)
    )
    return (await db.execute(query)).scalars().all()


async def for_domains(
    db: AsyncSession, domains: Iterable[str], *, since: datetime
) -> Sequence[Opportunity]:
    """Every opportunity about these companies observed since `since`,
    current or not: evidence fades by its own date (matching/intent.py)."""
    wanted = sorted(set(domains))
    if not wanted:
        return []
    query = (
        select(Opportunity)
        .where(Opportunity.domain.in_(wanted), Opportunity.observed_at >= since)
        .order_by(Opportunity.domain, Opportunity.observed_at.desc())
    )
    return (await db.execute(query)).scalars().all()


def text_of(row: Opportunity) -> OpportunityText:
    return OpportunityText(
        domain=row.domain, signal_type=row.signal_type, title=row.title, excerpt=row.excerpt
    )


async def feed_position(db: AsyncSession, *, name: str) -> datetime | None:
    value: datetime | None = await db.scalar(
        select(FeedCursor.position_at).where(FeedCursor.name == name)
    )
    return value


async def advance_feed(db: AsyncSession, *, name: str, to: datetime) -> None:
    """Never moves back: a late, older page cannot rewind the position."""
    statement = insert(FeedCursor).values(name=name, position_at=to)
    furthest = func.greatest(FeedCursor.position_at, statement.excluded.position_at)
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[FeedCursor.name],
            set_={"position_at": furthest, "updated_at": func.now()},
        )
    )
