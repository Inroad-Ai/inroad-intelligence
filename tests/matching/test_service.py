"""The caps and suppression around scoring (app/matching/service.py),
against real Postgres."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.matching import repository, service
from app.matching.constants import DAILY_CAP, FeedbackAction
from app.matching.models import Match
from app.profiles import repository as profiles_repository
from tests.support.factories import opportunity, opted_in, savepoint_sessions, store


async def matches_of(db, user_id) -> list[Match]:  # type: ignore[no-untyped-def]
    rows = await db.execute(select(Match).where(Match.user_id == user_id))
    return list(rows.scalars())


async def test_new_opportunities_become_matches_best_first_within_the_daily_cap(db_session):
    user = await opted_in(db_session)
    ids = await store(
        db_session,
        opportunity("Acme | Backend Engineer | Remote", excerpt="Python"),  # 0.7583
        opportunity("Acme | Backend Engineer | Remote"),  # 0.675
        opportunity("Acme | Backend Engineer | Remote"),
        opportunity("Acme | Backend Engineer | Remote"),
        opportunity("Acme | Backend Engineer | Onsite"),  # remote-only user: never
    )

    added = await service.match_new(savepoint_sessions(db_session), ids)

    found = await matches_of(db_session, user)
    assert added == len(found) == DAILY_CAP
    assert max(m.score for m in found) == pytest.approx(0.6 + 0.25 / 3 + 0.075, abs=1e-4)
    assert all(m.reasons[0] == "You target Backend Engineer" for m in found)


async def test_one_match_per_company_and_never_a_dismissed_one(db_session):
    user = await opted_in(db_session)
    sessions = savepoint_sessions(db_session)
    first = await store(db_session, opportunity(domain="acme.com"))
    await service.match_new(sessions, first)
    (match,) = await matches_of(db_session, user)
    await repository.record_feedback(
        db_session, user_id=user, match_id=match.id, action=FeedbackAction.DISMISSED
    )
    # Past the 30-day cooldown, the dismissal still holds.
    match.created_at = datetime.now(UTC) - timedelta(days=40)
    await db_session.flush()

    again = await store(db_session, opportunity(domain="acme.com"), opportunity(domain="b.com"))
    await service.match_new(sessions, again)

    assert sorted(m.domain for m in await matches_of(db_session, user)) == ["acme.com", "b.com"]


async def test_a_company_matched_recently_waits_for_its_cooldown(db_session):
    user = await opted_in(db_session)
    sessions = savepoint_sessions(db_session)
    await service.match_new(sessions, await store(db_session, opportunity(domain="acme.com")))
    await service.match_new(sessions, await store(db_session, opportunity(domain="acme.com")))
    assert len(await matches_of(db_session, user)) == 1


async def test_opportunities_that_are_not_current_are_never_matched(db_session):
    user = await opted_in(db_session)
    ids = await store(db_session, opportunity(is_current=False))
    assert await service.match_new(savepoint_sessions(db_session), ids) == 0
    assert await matches_of(db_session, user) == []


async def test_a_new_profile_is_scored_against_recent_opportunities_once(db_session):
    sessions = savepoint_sessions(db_session)
    await store(
        db_session,
        opportunity(domain="recent.com"),
        opportunity(domain="old.com", observed_at=datetime.now(UTC) - timedelta(days=60)),
    )
    user = await opted_in(db_session)

    await service.backfill(sessions)
    await service.backfill(sessions)  # nothing left to backfill

    assert [m.domain for m in await matches_of(db_session, user)] == ["recent.com"]
    profile = await profiles_repository.needing_backfill(db_session)
    assert user not in {p.user_id for p in profile}
