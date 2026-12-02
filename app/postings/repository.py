"""Open job postings read from inroad-sourcing's jobs feed. No user data."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.postings.gates import PostingFacts
from app.postings.models import Posting

_INSERTED: Any = literal_column("(xmax = 0)").label("inserted")


async def upsert(db: AsyncSession, rows: Iterable[dict[str, Any]]) -> list[UUID]:
    """Store each posting once by job_id, refreshing every field the feed
    carries: a board revises a job in place, and `last_seen_at` moves every
    time sourcing sees it again. `ingested_at` is this service's own and is
    not in the feed. Returns the ids stored for the first time."""
    new: list[UUID] = []
    for row in rows:
        statement = (
            insert(Posting)
            .values(**row)
            .on_conflict_do_update(
                index_elements=[Posting.job_id],
                set_={name: value for name, value in row.items() if name != "job_id"},
            )
            .returning(Posting.job_id, _INSERTED)
        )
        result = (await db.execute(statement)).one()
        if result.inserted:
            new.append(result.job_id)
    return new


def facts_of(row: Posting) -> PostingFacts:
    return PostingFacts(
        domain=row.domain,
        title=row.title,
        locations=tuple(row.locations),
        country=row.country,
        workplace_type=row.workplace_type,
        description=row.description,
        technologies=tuple(row.technologies),
    )


async def by_ids(db: AsyncSession, ids: Sequence[UUID]) -> Sequence[Posting]:
    if not ids:
        return []
    query = select(Posting).where(Posting.job_id.in_(ids))
    return (await db.execute(query)).scalars().all()


async def recent(db: AsyncSession, *, since: datetime, limit: int) -> Sequence[Posting]:
    """Postings sourcing first saw since `since`, newest first. A deliberate
    cross-user read of public data, for ranking against one user."""
    query = (
        select(Posting)
        .where(Posting.first_seen_at >= since)
        .order_by(Posting.first_seen_at.desc(), Posting.job_id)
        .limit(limit)
    )
    return (await db.execute(query)).scalars().all()
