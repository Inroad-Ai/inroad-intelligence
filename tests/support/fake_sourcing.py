"""A scripted inroad-sourcing signal feed behind httpx.MockTransport."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import httpx

from app.opportunities.client import FEED_PATH, SourcingFeedClient
from app.postings.client import FEED_PATH as JOBS_PATH
from app.postings.client import SourcingJobsClient

BASE = "http://sourcing.test"


def feed_item(created_at: datetime, **overrides: Any) -> dict[str, Any]:
    item = {
        "signal_id": str(uuid.uuid4()),
        "domain": f"c{uuid.uuid4().hex[:8]}.com",
        "signal_type": "hiring_announcement",
        "provider": "hn_hiring",
        "claim_source": "self_posted_third_party_site",
        "title": "Acme | Backend Engineer | Remote",
        "url": "https://news.ycombinator.com/item?id=1",
        "excerpt": "Acme | Backend Engineer | Remote",
        "event_date": {"start": "2026-10-01", "precision": "month", "basis": "thread_month"},
        "published_at": None,
        "is_current": True,
        "created_at": created_at.isoformat(),
    }
    item.update(overrides)
    return item


class FakeFeed:
    """Answers feed pages in turn and records each request's parameters. An
    int page answers that status instead."""

    def __init__(self, *pages: list[dict[str, Any]] | int, signed: bool = False) -> None:
        self.pages = list(pages)
        self.signed = signed  # a real Ed25519 token rather than the stub's
        self.params: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == FEED_PATH
        token = request.headers["authorization"]
        if self.signed:
            assert token.startswith("Bearer ey")
        else:
            assert token == "Bearer token-for-signals:read"
        self.params.append(dict(request.url.params))
        page = self.pages.pop(0) if self.pages else []
        if isinstance(page, int):
            return httpx.Response(page, json={"error": {"code": "x"}})
        cursor = f"cursor-{len(self.params)}" if page else self.params[-1].get("cursor")
        return httpx.Response(200, json={"generated_at": "x", "items": page, "next_cursor": cursor})

    def client(self) -> SourcingFeedClient:
        async def tokens(*, audience: str, scope: str) -> str:
            assert audience == "inroad-sourcing"
            return f"token-for-{scope}"

        return SourcingFeedClient(
            BASE, tokens, http=httpx.AsyncClient(transport=httpx.MockTransport(self))
        )


def job_item(first_seen_at: datetime, **overrides: Any) -> dict[str, Any]:
    item = {
        "job_id": str(uuid.uuid4()),
        "domain": f"c{uuid.uuid4().hex[:8]}.com",
        "provider": "greenhouse",
        "board_token": "acme",
        "external_id": uuid.uuid4().hex[:8],
        "title": "Senior Backend Engineer",
        "url": "https://boards.greenhouse.io/acme/jobs/1",
        "locations": ["Remote"],
        "workplace_type": "remote",
        "department": "Engineering",
        "employment_type": "full_time",
        "country": "US",
        "posted_at": None,
        "first_seen_at": first_seen_at.isoformat(),
        "last_seen_at": first_seen_at.isoformat(),
        "description": "We use Python, Django and Postgres.",
    }
    item.update(overrides)
    return item


class FakeJobs:
    """Answers jobs-feed pages in turn and records each request's
    parameters. An int page answers that status instead."""

    def __init__(self, *pages: list[dict[str, Any]] | int) -> None:
        self.pages = list(pages)
        self.params: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == JOBS_PATH
        assert request.headers["authorization"] == "Bearer token-for-signals:read"
        self.params.append(dict(request.url.params))
        page = self.pages.pop(0) if self.pages else []
        if isinstance(page, int):
            return httpx.Response(page, json={"error": {"code": "x"}})
        cursor = f"jobs-{len(self.params)}" if page else self.params[-1].get("cursor")
        return httpx.Response(200, json={"generated_at": "x", "items": page, "next_cursor": cursor})

    def client(self) -> SourcingJobsClient:
        async def tokens(*, audience: str, scope: str) -> str:
            assert audience == "inroad-sourcing"
            return f"token-for-{scope}"

        return SourcingJobsClient(
            BASE, tokens, http=httpx.AsyncClient(transport=httpx.MockTransport(self))
        )
