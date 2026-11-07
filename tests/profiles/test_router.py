"""Snapshots in and out (app/profiles). Real Postgres; each test rolled back."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.matching.models import Feedback, Match
from app.profiles.models import Profile
from tests.support.factories import matched, opted_in

SNAPSHOT = {
    "target_roles": ["Backend Engineer", " backend  engineer ", "Data Engineer"],
    "skills": ["Python", "", "Postgres"],
    "location": "Berlin, Germany",
    "work_preference": ["remote", "hybrid"],
    "followed_domains": ["Acme.com"],
    "years_experience": 3.6,
    "excluded_countries": ["IN"],
}


async def test_a_snapshot_is_stored_cleaned_and_queued_for_scoring(api_client, db_session):
    user_id = uuid.uuid4()
    response = await api_client.put(f"/v1/profiles/{user_id}", json=SNAPSHOT)
    assert response.status_code == 204
    row = await db_session.get(Profile, user_id)
    assert row is not None
    assert row.target_roles == ["Backend Engineer", "Data Engineer"]
    assert row.skills == ["Python", "Postgres"]
    assert (row.location, row.work_preference) == ("Berlin, Germany", ["hybrid", "remote"])
    assert row.followed_domains == ["acme.com"]
    assert row.years_experience == 3.6
    assert row.excluded_countries == ["IN"]
    assert row.matched_at is None


async def test_anything_beyond_the_snapshot_is_refused_without_echoing_it(api_client):
    body = {**SNAPSHOT, "resume_text": "Jane Doe, 10 Main St"}
    response = await api_client.put(f"/v1/profiles/{uuid.uuid4()}", json=body)
    assert response.status_code == 422
    assert "Jane Doe" not in response.text


async def test_years_of_experience_are_optional(api_client, db_session):
    user_id = uuid.uuid4()
    body = {k: v for k, v in SNAPSHOT.items() if k != "years_experience"}
    assert (await api_client.put(f"/v1/profiles/{user_id}", json=body)).status_code == 204
    row = await db_session.get(Profile, user_id)
    assert row is not None and row.years_experience is None


async def test_an_excluded_country_must_be_an_iso_code(api_client):
    body = {**SNAPSHOT, "excluded_countries": ["India"]}
    assert (await api_client.put(f"/v1/profiles/{uuid.uuid4()}", json=body)).status_code == 422


async def test_an_overlong_item_is_refused(api_client):
    body = {**SNAPSHOT, "skills": ["x" * 101]}
    assert (await api_client.put(f"/v1/profiles/{uuid.uuid4()}", json=body)).status_code == 422


async def test_opting_out_removes_the_snapshot_matches_and_feedback(api_client, db_session):
    user_id = await opted_in(db_session)
    match_id = await matched(db_session, user_id)
    other = await opted_in(db_session)
    await matched(db_session, other)
    feedback = {"user_id": str(user_id), "match_id": str(match_id), "action": "seen"}
    await api_client.post("/v1/feedback", json=feedback)

    assert (await api_client.delete(f"/v1/profiles/{user_id}")).status_code == 204

    assert await db_session.get(Profile, user_id) is None
    for model in (Match, Feedback):
        left = await db_session.scalar(
            select(func.count()).select_from(model).where(model.user_id == user_id)
        )
        assert left == 0
    assert await db_session.get(Profile, other) is not None  # nobody else's
