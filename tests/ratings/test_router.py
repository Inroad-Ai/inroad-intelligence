"""Ratings in, preferences out (app/ratings/router.py), per user."""

from __future__ import annotations

import uuid

from tests.support.service_tokens import bearer


def _rating(key: str, **fields) -> dict:
    return {
        "rating_key": key,
        "verdict": "down",
        "reasons": ["wrong_stack"],
        "domain": "acme.com",
        "skills": ["PHP", "Laravel"],
        "rated_at": "2026-11-05T10:00:00Z",
        **fields,
    }


async def _put(api_client, user_id: uuid.UUID, *ratings: dict) -> int:
    response = await api_client.put(
        f"/v1/ratings/{user_id}",
        json={"ratings": list(ratings)},
        headers=bearer("ratings:write"),
    )
    return response.status_code


async def _preferences(api_client, user_id: uuid.UUID) -> dict:
    response = await api_client.get(
        f"/v1/preferences/{user_id}", headers=bearer("preferences:read")
    )
    assert response.status_code == 200
    return response.json()


async def test_ratings_become_preferences_for_that_user_only(api_client):
    user, other = uuid.uuid4(), uuid.uuid4()
    assert await _put(api_client, user, _rating("php-dev"), _rating("laravel-dev")) == 204

    mine = await _preferences(api_client, user)
    theirs = await _preferences(api_client, other)

    assert {item["value"] for item in mine["avoid_skills"]} == {"PHP", "Laravel"}
    assert mine["ratings"] == 2
    assert theirs["ratings"] == 0 and theirs["avoid_skills"] == []


async def test_each_put_replaces_the_whole_set(api_client):
    user = uuid.uuid4()
    await _put(api_client, user, _rating("a"), _rating("b"), _rating("c"))
    await _put(api_client, user, _rating("a"))

    assert (await _preferences(api_client, user))["ratings"] == 1


async def test_an_empty_set_forgets_everything(api_client):
    user = uuid.uuid4()
    await _put(api_client, user, _rating("a"), _rating("b"))
    await _put(api_client, user)

    found = await _preferences(api_client, user)
    assert (found["ratings"], found["avoid_skills"]) == (0, [])


async def test_the_same_key_twice_keeps_the_newest(api_client):
    user = uuid.uuid4()
    await _put(
        api_client,
        user,
        _rating("k", verdict="up", reasons=[], rated_at="2026-11-05T11:00:00Z"),
        _rating("k"),
    )

    found = await _preferences(api_client, user)
    assert (found["ratings"], found["rated_down"]) == (1, 0)


async def test_an_unknown_reason_is_refused(api_client):
    status = await _put(api_client, uuid.uuid4(), _rating("k", reasons=["dislike"]))

    assert status == 422
