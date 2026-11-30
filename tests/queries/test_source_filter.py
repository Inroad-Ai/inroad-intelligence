"""The register `source` filter: results are limited to domains a register
named. The sourcing feed is a fake; no network."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app.main import app
from app.queries import filters
from app.queries.router import get_source_domains
from app.queries.source_client import (
    FEED_PATH,
    SourceDomainsClient,
    SourceDomainsError,
)
from tests.support.factories import opportunity, store
from tests.support.service_tokens import bearer


def _fake(domains: set[str] | Exception, calls: list):
    async def fetch(sources, days):
        calls.append((sources, days))
        if isinstance(domains, Exception):
            raise domains
        return domains

    return fetch


async def _query(api_client, filters_, expect=200):
    response = await api_client.post(
        "/v1/query-results",
        json={"user_id": str(uuid.uuid4()), "filters": filters_},
        headers=bearer("queries:read"),
    )
    assert response.status_code == expect, response.text
    return response.json()


def test_source_is_parsed_not_ignored():
    spec = filters.parse({"source": "SEC_Edgar", "days": 90})

    assert spec.sources == frozenset({"sec_edgar"})
    assert spec.ignored == ()
    assert spec.applied["source"] == "SEC_Edgar"


def test_no_source_means_no_register_limit():
    assert filters.parse({"signal": "open_jobs"}).sources is None


@pytest.mark.parametrize("value", ["", "bad source!", "x" * 41, 5, []])
def test_a_bad_source_is_refused_naming_only_the_key(value):
    with pytest.raises(filters.FilterError) as err:
        filters.parse({"source": value})
    assert str(err.value) == "source"


async def test_results_are_limited_to_the_registers_domains(api_client, db_session):
    await store(
        db_session,
        opportunity("A | Engineer", domain="listed.example"),
        opportunity("B | Engineer", domain="other.example"),
    )
    calls: list = []
    app.dependency_overrides[get_source_domains] = lambda: _fake({"listed.example"}, calls)

    body = await _query(api_client, {"source": "sec_edgar", "days": 90})

    assert [i["domain"] for i in body["items"]] == ["listed.example"]
    assert body["matched"] == 1
    assert body["ignored_filters"] == []
    assert calls == [(frozenset({"sec_edgar"}), 90)]


async def test_a_register_with_no_companies_gives_no_results(api_client, db_session):
    await store(db_session, opportunity("A | Engineer", domain="listed.example"))
    app.dependency_overrides[get_source_domains] = lambda: _fake(set(), [])

    body = await _query(api_client, {"source": "bluesky"})

    assert body["items"] == []


async def test_queries_without_source_never_call_sourcing(api_client, db_session):
    await store(db_session, opportunity("A | Engineer", domain="a.example"))
    calls: list = []
    app.dependency_overrides[get_source_domains] = lambda: _fake({"x.example"}, calls)

    body = await _query(api_client, {"signal": "open_jobs"})

    assert [i["domain"] for i in body["items"]] == ["a.example"]
    assert calls == []


async def test_an_unreadable_register_feed_is_a_503_not_unfiltered_results(api_client, db_session):
    await store(db_session, opportunity("A | Engineer", domain="a.example"))
    app.dependency_overrides[get_source_domains] = lambda: _fake(
        SourceDomainsError("status 500"), []
    )

    body = await _query(api_client, {"source": "sec_edgar"}, expect=503)

    assert body["error"]["code"] == "source_unavailable"
    assert "status 500" not in json.dumps(body)


def _client(handler) -> SourceDomainsClient:
    async def tokens(*, audience: str, scope: str) -> str:
        assert (audience, scope) == ("inroad-sourcing", "signals:read")
        return "tok"

    return SourceDomainsClient(
        "http://sourcing.test",
        tokens,
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


async def test_client_reads_each_source_and_unions_the_domains():
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == FEED_PATH
        assert request.headers["authorization"] == "Bearer tok"
        seen.append(dict(request.url.params))
        domain = "A.example" if request.url.params["source"] == "bluesky" else "b.example"
        return httpx.Response(200, json={"items": [{"domain": domain}], "total": 1})

    found = await _client(handler).domains(frozenset({"bluesky", "sec_edgar"}), 30)

    assert found == {"a.example", "b.example"}
    assert [s["source"] for s in seen] == ["bluesky", "sec_edgar"]
    assert all(s["days"] == "30" and s["limit"] == "5000" for s in seen)


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500, text="secret body"), httpx.Response(200, text="not json")],
)
async def test_client_failures_carry_no_response_body(response):
    with pytest.raises(SourceDomainsError) as err:
        await _client(lambda request: response).domains(frozenset({"x"}), 1)
    assert "secret" not in str(err.value)


async def test_client_unreachable_carries_only_the_error_type():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom with secret")

    with pytest.raises(SourceDomainsError) as err:
        await _client(handler).domains(frozenset({"x"}), 1)
    assert str(err.value) == "unreachable (ConnectError)"
