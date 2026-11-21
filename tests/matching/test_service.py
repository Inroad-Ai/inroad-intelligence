"""The caps and suppression around scoring (app/matching/service.py),
against real Postgres."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, func, select

from app.matching import repository, service
from app.matching.constants import DAILY_CAP, FeedbackAction
from app.matching.models import Match
from app.opportunities.models import Opportunity
from app.profiles import repository as profiles_repository
from tests.support.factories import opportunity, opted_in, savepoint_sessions, store


async def matches_of(db, user_id) -> list[Match]:  # type: ignore[no-untyped-def]
    rows = await db.execute(select(Match).where(Match.user_id == user_id))
    return list(rows.scalars())


async def unscored_count(db) -> int:  # type: ignore[no-untyped-def]
    query = select(func.count()).select_from(Opportunity).where(Opportunity.scored_at.is_(None))
    return int(await db.scalar(query))


async def test_new_opportunities_become_matches_best_first_within_the_daily_cap(db_session):
    user = await opted_in(db_session)
    await store(
        db_session,
        opportunity("Acme | Backend Engineer | Remote", excerpt="Python"),  # 0.7583
        opportunity("Acme | Backend Engineer | Remote"),  # 0.675
        opportunity("Acme | Backend Engineer | Remote"),
        opportunity("Acme | Backend Engineer | Remote"),
        opportunity("Acme | Backend Engineer | Onsite"),  # remote-only user: never
    )

    added = await service.match_pending(savepoint_sessions(db_session))

    found = await matches_of(db_session, user)
    assert added == len(found) == DAILY_CAP
    # Fit 0.7583, ranked with the company's intent: a hiring post this week, 0.7.
    assert max(m.score for m in found) == pytest.approx(0.7 * 0.7583 + 0.3 * 0.7, abs=1e-4)
    assert all(m.intent == pytest.approx(0.7) for m in found)
    assert all(m.reasons[0] == "You target Backend Engineer" for m in found)


async def test_one_match_per_company_and_never_a_dismissed_one(db_session):
    user = await opted_in(db_session)
    sessions = savepoint_sessions(db_session)
    await store(db_session, opportunity(domain="acme.com"))
    await service.match_pending(sessions)
    (match,) = await matches_of(db_session, user)
    await repository.record_feedback(
        db_session, user_id=user, match_id=match.id, action=FeedbackAction.DISMISSED
    )
    # Past the 30-day cooldown, the dismissal still holds.
    match.created_at = datetime.now(UTC) - timedelta(days=40)
    await db_session.flush()

    await store(db_session, opportunity(domain="acme.com"), opportunity(domain="b.com"))
    await service.match_pending(sessions)

    assert sorted(m.domain for m in await matches_of(db_session, user)) == ["acme.com", "b.com"]


async def test_a_company_matched_recently_waits_for_its_cooldown(db_session):
    user = await opted_in(db_session)
    sessions = savepoint_sessions(db_session)
    await store(db_session, opportunity(domain="acme.com"))
    await service.match_pending(sessions)
    await store(db_session, opportunity(domain="acme.com"))
    await service.match_pending(sessions)
    assert len(await matches_of(db_session, user)) == 1


async def test_opportunities_that_are_not_current_are_never_matched(db_session):
    user = await opted_in(db_session)
    await store(db_session, opportunity(is_current=False))
    assert await service.match_pending(savepoint_sessions(db_session)) == 0
    assert await matches_of(db_session, user) == []
    assert await unscored_count(db_session) == 0  # scored, just never a match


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


async def test_a_funded_company_ranks_first_and_its_evidence_is_kept(db_session):
    user = await opted_in(db_session)
    funded, plain = "funded-co.com", "plain-co.com"
    await store(
        db_session,
        opportunity("Funded | Backend Engineer | Remote", domain=funded),
        opportunity("Plain | Backend Engineer | Remote", domain=plain),
        opportunity("Funded raises a $12M Series A", domain=funded, signal_type="funding"),
    )

    await service.match_pending(savepoint_sessions(db_session))

    found = sorted(await matches_of(db_session, user), key=lambda m: -m.score)
    assert [m.domain for m in found] == [funded, plain]
    lead = found[0]
    assert lead.intent == pytest.approx(1 - 0.3 * 0.4)
    assert lead.reasons[-1] == "Raised funding (this week)"
    assert {row["signal_type"] for row in lead.evidence} == {"hiring_announcement", "funding"}
    assert found[1].intent == pytest.approx(0.7) and len(found[1].evidence) == 1


async def test_a_run_that_fails_partway_leaves_its_opportunities_for_the_next_run(
    db_session, monkeypatch
):
    first, second = await opted_in(db_session), await opted_in(db_session)
    await store(db_session, opportunity(domain="acme.com"), opportunity(domain="b.com"))
    sessions = savepoint_sessions(db_session)
    real = service._match_user
    calls = 0

    async def fails_on_the_second_user(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ConnectionError("database connection dropped")
        return await real(*args, **kwargs)

    monkeypatch.setattr(service, "_match_user", fails_on_the_second_user)
    with pytest.raises(ConnectionError):
        await service.match_pending(sessions)

    # Nothing from the failed run was kept, not even the first user's matches,
    # and both opportunities are still waiting.
    assert await matches_of(db_session, first) == []
    assert await unscored_count(db_session) == 2

    monkeypatch.setattr(service, "_match_user", real)
    assert await service.match_pending(sessions) == 4
    assert await service.match_pending(sessions) == 0  # nothing left, no repeats
    for user in (first, second):
        assert sorted(m.domain for m in await matches_of(db_session, user)) == [
            "acme.com",
            "b.com",
        ]
    assert await unscored_count(db_session) == 0


async def test_scored_opportunities_are_never_scored_again(db_session):
    sessions = savepoint_sessions(db_session)
    first = await opted_in(db_session)
    await store(db_session, opportunity(domain="acme.com"))
    assert await service.match_pending(sessions) == 1

    # A user who opts in later gets it through the backfill, not by rescoring.
    later = await opted_in(db_session)
    assert await service.match_pending(sessions) == 0
    assert await matches_of(db_session, later) == []
    assert len(await matches_of(db_session, first)) == 1


async def test_a_backlog_is_scored_in_batches_oldest_first(db_session, monkeypatch):
    monkeypatch.setattr(service, "PENDING_BATCH", 2)
    sessions = savepoint_sessions(db_session)
    now = datetime.now(UTC)
    await store(
        db_session,
        *(opportunity(is_current=False, observed_at=now - timedelta(minutes=i)) for i in range(5)),
    )

    await service.match_pending(sessions)
    assert await unscored_count(db_session) == 3
    oldest = await db_session.scalar(
        select(func.min(Opportunity.observed_at)).where(Opportunity.scored_at.is_not(None))
    )
    assert oldest == now - timedelta(minutes=4)

    await service.match_pending(sessions)
    await service.match_pending(sessions)
    assert await unscored_count(db_session) == 0


async def queries_to_match_pending(db, sessions) -> int:  # type: ignore[no-untyped-def]
    count = 0

    def counted(*_args, **_kwargs) -> None:  # type: ignore[no-untyped-def]
        nonlocal count
        count += 1

    engine = db.bind.sync_engine
    event.listen(engine, "before_cursor_execute", counted)
    try:
        await service.match_pending(sessions)
    finally:
        event.remove(engine, "before_cursor_execute", counted)
    return count


async def test_the_queries_per_run_do_not_grow_with_the_number_of_users(db_session):
    sessions = savepoint_sessions(db_session)
    # Jobs no profile fits, so no matches are written: only the lookups count.
    designers = [opportunity("Acme | Product Designer | Remote") for _ in range(3)]

    await opted_in(db_session)
    await store(db_session, *designers)
    one_user = await queries_to_match_pending(db_session, sessions)

    for _ in range(9):
        await opted_in(db_session)
    await store(db_session, *(opportunity("Acme | Product Designer | Remote") for _ in range(3)))
    ten_users = await queries_to_match_pending(db_session, sessions)

    assert ten_users == one_user
