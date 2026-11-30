"""The `visa` filter: results are limited to domains a sponsor register lists.
The sourcing endpoint is a fake; no network."""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app.main import app
from app.queries import filters
from app.queries.router import get_source_domains, get_visa_domains
from app.queries.source_client import (
    VISA_PATH,
    SourceDomainsError,
    VisaDomainsClient,
)
from tests.support.factories import opportunity, store
from tests.support.service_tokens import bearer


def _fake(domains: set[str] | Exception, calls: list):
    async def fetch(registers):
        calls.append(registers)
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


def test_visa_is_parsed_not_ignored():
    spec = filters.parse({"visa": "UK_Sponsor"})

    assert spec.visa_registers == frozenset({"uk_sponsor"})
    assert spec.ignored == ()


def test_no_visa_means_no_register_limit():
    assert filters.parse({"signal": "open_jobs"}).visa_registers is None


@pytest.mark.parametrize("value", ["", "bad register!", "x" * 41, 5, []])
def test_a_bad_register_is_refused_naming_only_the_key(value):
    with pytest.raises(filters.FilterError) as err:
        filters.parse({"visa": value})
    assert str(err.value) == "visa"


async def test_results_are_limited_to_sponsor_domains_and_role(api_client, db_session):
    await store(
        db_session,
        opportunity("Backend Engineer", domain="sponsor.example"),
        opportunity("Backend Engineer", domain="other.example"),
        opportunity("Sales Manager", domain="sponsor2.example"),
    )
    calls: list = []
    app.dependency_overrides[get_visa_domains] = lambda: _fake(
        {"sponsor.example", "sponsor2.example"}, calls
    )

    body = await _query(api_client, {"visa": "uk_sponsor", "role_keyword": "engineer"})

    assert [i["domain"] for i in body["items"]] == ["sponsor.example"]
    assert body["ignored_filters"] == []
    assert calls == [frozenset({"uk_sponsor"})]


async def test_an_empty_register_gives_no_results(api_client, db_session):
    await store(db_session, opportunity("A | Engineer", domain="a.example"))
    app.dependency_overrides[get_visa_domains] = lambda: _fake(set(), [])

    assert (await _query(api_client, {"visa": "nl_sponsor"}))["items"] == []


async def test_visa_and_source_must_both_hold(api_client, db_session):
    await store(
        db_session,
        opportunity("A | Engineer", domain="both.example"),
        opportunity("B | Engineer", domain="visa-only.example"),
    )
    app.dependency_overrides[get_visa_domains] = lambda: _fake(
        {"both.example", "visa-only.example"}, []
    )

    async def source(sources, days):
        return {"both.example"}

    app.dependency_overrides[get_source_domains] = lambda: source

    body = await _query(api_client, {"visa": "uk_sponsor", "source": "sec_edgar"})

    assert [i["domain"] for i in body["items"]] == ["both.example"]


async def test_queries_without_visa_never_call_sourcing(api_client, db_session):
    await store(db_session, opportunity("A | Engineer", domain="a.example"))
    calls: list = []
    app.dependency_overrides[get_visa_domains] = lambda: _fake({"x.example"}, calls)

    body = await _query(api_client, {"signal": "open_jobs"})

    assert [i["domain"] for i in body["items"]] == ["a.example"]
    assert calls == []


async def test_an_unreadable_register_is_a_503_not_unfiltered_results(api_client, db_session):
    await store(db_session, opportunity("A | Engineer", domain="a.example"))
    app.dependency_overrides[get_visa_domains] = lambda: _fake(SourceDomainsError("status 500"), [])

    body = await _query(api_client, {"visa": "uk_sponsor"}, expect=503)

    assert body["error"]["code"] == "source_unavailable"
    assert "status 500" not in json.dumps(body)


def _client(handler) -> VisaDomainsClient:
    async def tokens(*, audience: str, scope: str) -> str:
        assert (audience, scope) == ("inroad-sourcing", "signals:read")
        return "tok"

    return VisaDomainsClient(
        "http://sourcing.test",
        tokens,
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


async def test_client_reads_the_register_and_lowercases_domains():
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == VISA_PATH
        assert request.headers["authorization"] == "Bearer tok"
        seen.append(dict(request.url.params))
        return httpx.Response(200, json={"domains": ["A.example"], "register": "uk_sponsor"})

    found = await _client(handler).visa_domains(frozenset({"uk_sponsor"}))

    assert found == {"a.example"}
    assert seen == [{"register": "uk_sponsor", "limit": "5000"}]


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500, text="secret body"), httpx.Response(200, json={"nope": 1})],
)
async def test_client_failures_carry_no_body(response):
    with pytest.raises(SourceDomainsError) as err:
        await _client(lambda request: response).visa_domains(frozenset({"uk_sponsor"}))
    assert "secret" not in str(err.value)


async def test_client_unreachable_names_only_the_error_type():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom secret")

    with pytest.raises(SourceDomainsError) as err:
        await _client(handler).visa_domains(frozenset({"uk_sponsor"}))
    assert "secret" not in str(err.value)
