"""Public opportunities read from inroad-sourcing's feed, and how far the
feed has been read. No user data."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, literal_column, or_, select, update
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


async def unscored(db: AsyncSession, *, limit: int) -> Sequence[Opportunity]:
    """Opportunities not yet scored against the opted-in users, oldest
    first: the ones a run that failed before committing left behind, and
    the ones read since."""
    query = (
        select(Opportunity)
        .where(Opportunity.scored_at.is_(None))
        .order_by(Opportunity.observed_at, Opportunity.signal_id)
        .limit(limit)
    )
    return (await db.execute(query)).scalars().all()


async def mark_scored(db: AsyncSession, ids: Sequence[UUID], *, at: datetime) -> None:
    """Commit this with the matches it produced, never apart from them."""
    if not ids:
        return
    await db.execute(
        update(Opportunity)
        .where(Opportunity.signal_id.in_(ids), Opportunity.scored_at.is_(None))
        .values(scored_at=at)
    )


async def recent_current(db: AsyncSession, *, since: datetime) -> Sequence[Opportunity]:
    query = (
        select(Opportunity)
        .where(Opportunity.is_current.is_(True), Opportunity.observed_at >= since)
        .order_by(Opportunity.observed_at, Opportunity.signal_id)
    )
    return (await db.execute(query)).scalars().all()


async def search(
    db: AsyncSession,
    *,
    since: datetime,
    signal_types: Collection[str] | None,
    keyword_groups: Sequence[Sequence[str]],
    type_terms: Mapping[str, Sequence[str]],
    limit: int,
) -> Sequence[Opportunity]:
    """Current opportunities since `since`, newest first. A cross-user read
    of public data. Each keyword group needs one of its terms in the title or
    excerpt; so does a signal type listed in `type_terms` (a coarse filter;
    the caller checks whole words)."""
    query = select(Opportunity).where(
        Opportunity.is_current.is_(True), Opportunity.observed_at >= since
    )
    if signal_types:
        query = query.where(Opportunity.signal_type.in_(sorted(signal_types)))
    for group in keyword_groups:
        query = query.where(or_(*_likes(group)))
    for kind, terms in type_terms.items():
        query = query.where(or_(Opportunity.signal_type != kind, *_likes(terms)))
    query = query.order_by(Opportunity.observed_at.desc(), Opportunity.signal_id).limit(limit)
    return (await db.execute(query)).scalars().all()


def _likes(terms: Iterable[str]) -> list[Any]:
    return [
        column.ilike(f"%{_escape_like(term)}%", escape="\\")
        for term in terms
        for column in (Opportunity.title, Opportunity.excerpt)
    ]


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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
