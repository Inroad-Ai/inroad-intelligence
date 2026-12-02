"""The ranked read the Opportunities page calls (app/postings/service.py's
`ranked`) against real Postgres."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.errors import AppError
from app.matching.scoring import ProfileSnapshot
from app.postings import repository, service
from app.postings.schemas import OpportunityIn
from app.postings.skills import mentioned
from app.profiles import repository as profiles_repository

STACK = "We run Python, Django, PostgreSQL and Docker, on Kubernetes."


async def store(db, **overrides):  # type: ignore[no-untyped-def]
    row = {
        "job_id": uuid.uuid4(),
        "domain": f"c{uuid.uuid4().hex[:8]}.com",
        "provider": "greenhouse",
        "board_token": "acme",
        "external_id": uuid.uuid4().hex[:8],
        "title": "Senior Backend Engineer",
        "url": "https://boards.greenhouse.io/acme/jobs/1",
        "locations": ["Remote, Pakistan"],
        "workplace_type": None,
        "department": None,
        "employment_type": None,
        "country": "PK",
        "posted_at": None,
        "first_seen_at": datetime.now(UTC) - timedelta(days=1),
        "last_seen_at": datetime.now(UTC),
        "description": STACK,
    }
    row.update(overrides)
    # Ingest works the technologies out once and stores them; a row written
    # straight to the table has to do the same or it reads as "not stated".
    row.setdefault("technologies", sorted(mentioned(row["description"])))
    await repository.upsert(db, [row])
    return row


async def opt_in(db, **overrides):  # type: ignore[no-untyped-def]
    user_id = uuid.uuid4()
    fields = {
        "target_roles": ("Backend Engineer",),
        "skills": ("Python", "Django"),
        "location": "Lahore, Pakistan",
        "work_preference": frozenset({"remote"}),
        "followed_domains": frozenset(),
        "years_experience": 5.0,
        "excluded_countries": frozenset(),
    }
    fields.update(overrides)
    await profiles_repository.upsert(
        db, user_id=user_id, snapshot=ProfileSnapshot(**fields), now=datetime.now(UTC)
    )
    return user_id


async def test_a_request_with_neither_a_profile_nor_a_snapshot_is_refused(db_session):
    with pytest.raises(AppError) as caught:
        await service.ranked(db_session, OpportunityIn(user_id=uuid.uuid4(), limit=10))

    assert caught.value.code == "profile_required"


async def test_a_user_who_never_opted_in_is_served_from_the_profile_sent(db_session):
    row = await store(db_session)
    user_id = uuid.uuid4()

    page = await service.ranked(
        db_session,
        OpportunityIn(
            user_id=user_id,
            limit=25,
            profile={
                "target_roles": ["Backend Engineer"],
                "skills": ["Python", "Django"],
                "location": "Lahore, Pakistan",
                "work_preference": ["remote"],
                "years_experience": 5.0,
            },
        ),
    )

    assert any(item.job_id == row["job_id"] for item in page.items)
    # Being shown the page must never opt someone into alerts.
    assert await profiles_repository.get(db_session, user_id=user_id) is None


async def test_a_fitting_posting_comes_back_with_its_breakdown(db_session):
    row = await store(db_session)
    user_id = await opt_in(db_session)

    page = await service.ranked(db_session, OpportunityIn(user_id=user_id, limit=25))

    found = [item for item in page.items if item.job_id == row["job_id"]]
    assert len(found) == 1
    assert found[0].relevance.stated is True
    assert set(found[0].relevance.matched) == {"Python", "Django"}
    assert "Docker" in found[0].relevance.missing
    assert found[0].place is not None


async def test_a_posting_in_another_family_is_left_out(db_session):
    row = await store(db_session, title="Senior Frontend Engineer")
    user_id = await opt_in(db_session)

    page = await service.ranked(db_session, OpportunityIn(user_id=user_id, limit=25))

    assert all(item.job_id != row["job_id"] for item in page.items)


async def test_a_posting_rejected_only_on_place_is_a_near_miss(db_session):
    row = await store(db_session, locations=["Remote, United States"], country="US")
    user_id = await opt_in(db_session)

    page = await service.ranked(db_session, OpportunityIn(user_id=user_id, limit=25))

    assert all(item.job_id != row["job_id"] for item in page.items)
    near = [miss for miss in page.near_misses if miss.job_id == row["job_id"]]
    assert len(near) == 1
    assert "only within" in near[0].reason


async def test_one_result_per_company(db_session):
    domain = f"c{uuid.uuid4().hex[:8]}.com"
    await store(db_session, domain=domain, title="Senior Backend Engineer")
    await store(db_session, domain=domain, title="Backend Engineer")
    user_id = await opt_in(db_session)

    page = await service.ranked(db_session, OpportunityIn(user_id=user_id, limit=25))

    assert [item.domain for item in page.items].count(domain) == 1


async def test_a_posting_with_no_text_ranks_below_one_that_states_its_stack(db_session):
    quiet = await store(db_session, description=None)
    stated = await store(db_session)
    user_id = await opt_in(db_session)

    page = await service.ranked(db_session, OpportunityIn(user_id=user_id, limit=100))

    order = [item.job_id for item in page.items]
    if quiet["job_id"] in order:
        assert order.index(stated["job_id"]) < order.index(quiet["job_id"])
    assert stated["job_id"] in order
