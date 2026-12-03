"""A-03 on every /v1 route: no keys means unavailable, each route its own
scope, only trusted issuers."""

from __future__ import annotations

import uuid

import pytest

from app.core.security.service_auth import get_service_auth
from app.main import app
from tests.support.service_tokens import Issuer, bearer

STRANGER = Issuer("inroad-web", "k-web")


async def test_without_configured_keys_every_route_is_unavailable(api_client):
    app.dependency_overrides[get_service_auth] = lambda: None
    response = await api_client.get("/v1/matches")
    assert (response.status_code, response.json()["error"]["code"]) == (
        503,
        "service_auth_unavailable",
    )


@pytest.mark.parametrize(
    ("method", "path", "scope"),
    [
        ("GET", "/v1/matches", "profiles:write"),
        ("DELETE", f"/v1/profiles/{uuid.uuid4()}", "matches:read"),
        ("POST", "/v1/feedback", "matches:read"),
        ("PUT", f"/v1/ratings/{uuid.uuid4()}", "preferences:read"),
        ("GET", f"/v1/preferences/{uuid.uuid4()}", "ratings:write"),
        ("POST", "/v1/query-results", "matches:read"),
    ],
)
async def test_each_route_needs_its_own_scope(api_client, method, path, scope):
    response = await api_client.request(method, path, headers=bearer(scope), json={})
    assert response.json()["error"]["code"] == "insufficient_scope"


async def test_an_untrusted_issuer_is_refused(api_client):
    response = await api_client.get("/v1/matches", headers=bearer(issuer=STRANGER))
    assert response.status_code == 401
