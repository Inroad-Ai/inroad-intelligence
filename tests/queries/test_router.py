"""POST /v1/query-results: filters in, a ranked, personalized list out."""

from __future__ import annotations

import uuid

from tests.support.factories import opportunity, opted_in, store
from tests.support.service_tokens import bearer


async def _query(api_client, user_id, filters, **extra) -> dict:
    response = await api_client.post(
        "/v1/query-results",
        json={"user_id": str(user_id), "filters": filters, **extra},
        headers=bearer("queries:read"),
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _rate_down(api_client, user_id, keys, **fields) -> None:
    ratings = [
        {
            "rating_key": key,
            "verdict": "down",
            "reasons": ["wrong_stack"],
            "domain": f"{key}.com",
            "rated_at": "2026-11-05T10:00:00Z",
            **fields,
        }
        for key in keys
    ]
    response = await api_client.put(
        f"/v1/ratings/{user_id}", json={"ratings": ratings}, headers=bearer("ratings:write")
    )
    assert response.status_code == 204


async def test_hiring_query_ranks_the_users_stack_first(api_client, db_session):
    await store(
        db_session,
        opportunity("A | Backend Engineer Python | Remote", domain="py.example"),
        opportunity("B | Frontend Engineer React", domain="react.example"),
    )
    user = await opted_in(db_session)

    body = await _query(api_client, user, {"signal": "open_jobs", "role_keyword": "engineer"})

    assert body["personalized"] is True
    assert [i["domain"] for i in body["items"]] == ["py.example", "react.example"]
    assert body["items"][0]["reasons"]


async def test_learned_avoids_hide_results_for_that_user_only(api_client, db_session):
    await store(
        db_session,
        opportunity("A | Backend Engineer PHP Laravel", domain="php.example"),
        opportunity("B | Backend Engineer Python", domain="py.example"),
    )
    user, other = await opted_in(db_session), await opted_in(db_session)
    await _rate_down(api_client, user, ("a", "b"), skills=["PHP"])

    mine = await _query(api_client, user, {"signal": "open_jobs"})
    theirs = await _query(api_client, other, {"signal": "open_jobs"})

    assert [i["domain"] for i in mine["items"]] == ["py.example"]
    assert {i["domain"] for i in theirs["items"]} == {"php.example", "py.example"}


async def test_funding_query_filters_by_keyword_and_one_row_per_company(api_client, db_session):
    await store(
        db_session,
        opportunity("Acme raises $5M for AI", domain="ai.example", signal_type="funding"),
        opportunity("Acme extends round, AI", domain="ai.example", signal_type="funding"),
        opportunity("Bakery raises $1M", domain="bread.example", signal_type="funding"),
    )
    user = await opted_in(db_session)

    body = await _query(api_client, user, {"signal": "funding_recent", "industry": "ai"})

    assert [i["domain"] for i in body["items"]] == ["ai.example"]
    assert body["items"][0]["signal_count"] == 2


async def test_threshold_needs_that_many_signals_per_company(api_client, db_session):
    await store(
        db_session,
        *[opportunity(f"Many | Engineer {n}", domain="many.example") for n in range(3)],
        opportunity("One | Engineer", domain="one.example"),
    )
    user = await opted_in(db_session)

    body = await _query(api_client, user, {"signal": "open_jobs", "threshold": 3})

    assert [i["domain"] for i in body["items"]] == ["many.example"]


async def test_unsupported_filters_are_reported_not_applied(api_client, db_session):
    await store(db_session, opportunity(domain="x.example"))
    user = await opted_in(db_session)

    body = await _query(api_client, user, {"signal": "open_jobs", "visa": "uk_sponsor"})

    assert body["ignored_filters"] == ["visa"]
    assert len(body["items"]) == 1


async def test_a_user_without_a_profile_still_gets_results(api_client, db_session):
    await store(db_session, opportunity(domain="x.example"))

    body = await _query(api_client, uuid.uuid4(), {"signal": "open_jobs"})

    assert body["personalized"] is False
    assert [i["domain"] for i in body["items"]] == ["x.example"]


async def test_limit_caps_the_list(api_client, db_session):
    await store(db_session, *[opportunity(f"Co{n} | Engineer") for n in range(5)])
    user = await opted_in(db_session)

    body = await _query(api_client, user, {"signal": "open_jobs"}, limit=2)

    assert len(body["items"]) == 2


async def test_a_bad_filter_value_is_a_422_naming_only_the_key(api_client):
    response = await api_client.post(
        "/v1/query-results",
        json={"user_id": str(uuid.uuid4()), "filters": {"days": "secret-value"}},
        headers=bearer("queries:read"),
    )
    assert response.status_code == 422
    assert "secret-value" not in response.text


async def test_the_profile_in_the_body_ranks_instead_of_the_stored_one(api_client, db_session):
    await store(
        db_session,
        opportunity("A | Backend Engineer Java Spring", domain="java.example"),
        opportunity("B | Backend Engineer Python", domain="py.example"),
    )
    user = await opted_in(db_session)

    stored = await _query(api_client, user, {"signal": "open_jobs"})
    inline = await _query(
        api_client,
        user,
        {"signal": "open_jobs"},
        profile={"target_roles": ["Backend Engineer"], "skills": ["Java", "Spring"]},
    )

    assert stored["items"][0]["domain"] == "py.example"
    assert inline["personalized"] is True
    assert inline["items"][0]["domain"] == "java.example"


async def test_an_unknown_user_with_an_inline_profile_is_personalized_and_cached(
    api_client, db_session
):
    from app.profiles import repository

    await store(db_session, opportunity("A | Backend Engineer Java", domain="java.example"))
    user = uuid.uuid4()
    profile = {"target_roles": ["Backend Engineer"], "skills": ["Java"]}

    body = await _query(api_client, user, {"signal": "open_jobs"}, profile=profile)

    assert body["personalized"] is True
    row = await repository.get(db_session, user_id=user)
    assert row is not None and list(row.skills) == ["Java"]


async def test_an_unchanged_inline_profile_does_not_restart_matching(api_client, db_session):
    from datetime import UTC, datetime

    from app.profiles import repository

    await store(db_session, opportunity("A | Backend Engineer Java", domain="java.example"))
    user = uuid.uuid4()
    profile = {"target_roles": ["Backend Engineer"], "skills": ["Java"]}
    await _query(api_client, user, {"signal": "open_jobs"}, profile=profile)
    await repository.mark_matched(db_session, user_id=user, at=datetime.now(UTC))
    await db_session.commit()

    await _query(api_client, user, {"signal": "open_jobs"}, profile=profile)

    row = await repository.get(db_session, user_id=user)
    await db_session.refresh(row)
    assert row.matched_at is not None


async def test_an_inline_profile_with_extra_fields_is_refused(api_client):
    response = await api_client.post(
        "/v1/query-results",
        json={
            "user_id": str(uuid.uuid4()),
            "filters": {"signal": "open_jobs"},
            "profile": {"skills": ["Java"], "email": "a@b.c"},
        },
        headers=bearer("queries:read"),
    )
    assert response.status_code == 422
