from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.security.service_auth import get_service_auth
from app.core.security.service_auth_keys import build_binding
from app.core.settings import settings
from app.main import app
from app.matching.models import Match
from app.profiles.models import Profile
from tests.support.factories import matched, opted_in
from tests.support.service_tokens import Issuer, bearer, trusted

ADMIN = Issuer("inroad-admin", "k-admin")


def test_admin_rebuild_route_is_not_published() -> None:
    assert "/internal/admin/users/{user_id}/rebuild" not in app.openapi()["paths"]


@pytest.mark.asyncio
async def test_admin_delete_removes_profile_and_matches_idempotently(
    api_client, db_session, monkeypatch
):
    user_id = await opted_in(db_session)
    await matched(db_session, user_id)
    await db_session.flush()
    app.dependency_overrides[get_service_auth] = lambda: build_binding(trusted(ADMIN.entry()))
    monkeypatch.setattr(settings, "admin_callers", ["inroad-admin"])
    headers = {
        **bearer("admin:write", ADMIN),
        "Inroad-Admin-Actor": str(uuid4()),
        "Inroad-Admin-Reason": "data_request",
    }

    first = await api_client.delete(f"/internal/admin/users/{user_id}", headers=headers)
    second = await api_client.delete(f"/internal/admin/users/{user_id}", headers=headers)

    assert first.status_code == second.status_code == 204
    assert await db_session.get(Profile, user_id) is None
    assert await db_session.scalar(select(func.count()).select_from(Match)) == 0


@pytest.mark.asyncio
async def test_admin_delete_requires_write_scope_and_attribution(api_client, monkeypatch):
    app.dependency_overrides[get_service_auth] = lambda: build_binding(trusted(ADMIN.entry()))
    monkeypatch.setattr(settings, "admin_callers", ["inroad-admin"])
    user_id = uuid4()

    read_only = await api_client.delete(
        f"/internal/admin/users/{user_id}",
        headers={
            **bearer("admin:read", ADMIN),
            "Inroad-Admin-Actor": str(uuid4()),
            "Inroad-Admin-Reason": "data_request",
        },
    )
    missing_attribution = await api_client.delete(
        f"/internal/admin/users/{user_id}", headers=bearer("admin:write", ADMIN)
    )

    assert read_only.status_code == 403
    assert missing_attribution.status_code == 422
