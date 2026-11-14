"""Matches out and feedback in (app/matching/router.py)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.matching.models import Feedback
from tests.support.factories import matched, opted_in


async def test_matches_page_by_cursor_and_resume_exactly(api_client, db_session):
    start = (await api_client.get("/v1/matches", params={"limit": 200})).json()["next_cursor"]
    users = [await opted_in(db_session) for _ in range(3)]
    ids = {str(await matched(db_session, user)) for user in users}

    seen: list[dict] = []
    cursor = start
    while True:
        params = {"limit": 2, **({"cursor": cursor} if cursor else {})}
        body = (await api_client.get("/v1/matches", params=params)).json()
        if not body["items"]:
            assert body["next_cursor"] == cursor
            break
        seen += body["items"]
        cursor = body["next_cursor"]

    assert {item["match_id"] for item in seen} >= ids
    ours = [item for item in seen if item["match_id"] in ids]
    assert {item["user_id"] for item in ours} == {str(u) for u in users}
    assert ours[0]["reasons"] == ["You target Backend Engineer"]
    assert ours[0]["provider"] == "hn_hiring" and ours[0]["kind"] == "hiring_fit"
    assert ours[0]["event_start"] == datetime.now(UTC).date().isoformat()
    # A match made before intent was scored still reads, with no evidence.
    assert all("intent" in item and isinstance(item["evidence"], list) for item in ours)


async def test_a_bad_cursor_is_rejected(api_client):
    assert (await api_client.get("/v1/matches", params={"cursor": "%%%"})).status_code == 422


async def test_feedback_is_recorded_once_per_action(api_client, db_session):
    user_id = await opted_in(db_session)
    match_id = await matched(db_session, user_id)
    body = {"user_id": str(user_id), "match_id": str(match_id), "action": "dismissed"}
    for _ in range(2):
        assert (await api_client.post("/v1/feedback", json=body)).status_code == 204
    count = await db_session.scalar(
        select(func.count()).select_from(Feedback).where(Feedback.match_id == match_id)
    )
    assert count == 1


async def test_feedback_on_another_users_match_is_not_found(api_client, db_session):
    match_id = await matched(db_session, await opted_in(db_session))
    body = {"user_id": str(uuid.uuid4()), "match_id": str(match_id), "action": "dismissed"}
    response = await api_client.post("/v1/feedback", json=body)
    assert (response.status_code, response.json()["error"]["code"]) == (404, "match_not_found")
