"""Builders shared by the database tests. Every value is synthetic."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory
from app.matching import repository as matching_repository
from app.matching.constants import HIRING, MatchKind
from app.matching.scoring import MatchScore, ProfileSnapshot
from app.opportunities import repository as opportunities_repository
from app.profiles import repository as profiles_repository


def savepoint_sessions(db: AsyncSession) -> SessionFactory:
    """Sessions on the test's connection whose commits are savepoints, so
    the test's rollback still removes everything."""
    connection = db.bind

    def sessions() -> AsyncSession:
        return AsyncSession(
            bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )

    return sessions


def opportunity(
    title: str = "Acme | Backend Engineer | Remote",
    *,
    domain: str | None = None,
    signal_type: str = HIRING,
    is_current: bool = True,
    observed_at: datetime | None = None,
    excerpt: str | None = None,
    event_start: date | None = None,
) -> dict[str, Any]:
    signal_id = uuid.uuid4()
    return {
        "signal_id": signal_id,
        "domain": domain or f"c{signal_id.hex[:10]}.com",
        "signal_type": signal_type,
        "provider": "hn_hiring",
        "claim_source": "self_posted_third_party_site",
        "title": title,
        "url": f"https://news.ycombinator.com/item?id={signal_id.int % 10**8}",
        "excerpt": excerpt,
        # Today unless given: hiring intent fades with age (matching/intent.py).
        "event_start": event_start or datetime.now(UTC).date(),
        "is_current": is_current,
        "observed_at": observed_at or datetime.now(UTC),
    }


async def store(db: AsyncSession, *rows: dict[str, Any]) -> list[uuid.UUID]:
    return await opportunities_repository.upsert(db, rows)


async def opted_in(db: AsyncSession, **overrides: Any) -> uuid.UUID:
    values: dict[str, Any] = {
        "target_roles": ("Backend Engineer",),
        "skills": ("Python",),
        "location": None,
        "work_preference": frozenset({"remote"}),
        "followed_domains": frozenset(),
    }
    values.update(overrides)
    user_id = uuid.uuid4()
    await profiles_repository.upsert(
        db, user_id=user_id, snapshot=ProfileSnapshot(**values), now=datetime.now(UTC)
    )
    return user_id


async def matched(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    """A stored opportunity matched to the user, as the scorer would."""
    (signal_id,) = await store(db, opportunity(domain="acme.com"))
    match_id = await matching_repository.add(
        db,
        user_id=user_id,
        signal_id=signal_id,
        domain="acme.com",
        match=MatchScore(MatchKind.HIRING_FIT, 0.8, ("You target Backend Engineer",)),
    )
    assert match_id is not None
    return match_id
