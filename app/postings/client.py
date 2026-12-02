"""Reads inroad-sourcing's jobs feed, with a short-lived A-03 token per
call. Same scope and the same rules as the signal feed client: no
redirects and no environment proxies, since either would see the bearer
token."""

from __future__ import annotations

from datetime import datetime

import httpx
from pydantic import ValidationError

from app.core.security.service_tokens import TokenProvider
from app.postings.schemas import JobPage

SOURCING_AUDIENCE = "inroad-sourcing"
FEED_SCOPE = "signals:read"
FEED_PATH = "/v1/jobs/feed"


class SourcingJobsError(Exception):
    """The feed could not be read this time. Carries a short reason, never a
    response body or a token."""


class SourcingJobsClient:
    def __init__(
        self,
        base_url: str,
        tokens: TokenProvider,
        *,
        http: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        if not base_url.startswith(("https://", "http://")):
            raise SourcingJobsError("sourcing base URL must be http(s)")
        self._base_url = base_url.rstrip("/")
        self._tokens = tokens
        self._http = http or httpx.AsyncClient(
            timeout=timeout_seconds, follow_redirects=False, trust_env=False
        )

    async def page(
        self, *, limit: int, since: datetime | None = None, cursor: str | None = None
    ) -> JobPage:
        params: dict[str, str | int] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        elif since is not None:
            params["since"] = since.isoformat()
        token = await self._tokens(audience=SOURCING_AUDIENCE, scope=FEED_SCOPE)
        try:
            response = await self._http.get(
                f"{self._base_url}{FEED_PATH}",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError as exc:
            raise SourcingJobsError(f"unreachable ({type(exc).__name__})") from None
        if response.status_code != 200:
            raise SourcingJobsError(f"status {response.status_code}")
        try:
            return JobPage.model_validate_json(response.content)
        except ValidationError:
            raise SourcingJobsError("unexpected response shape") from None

    async def aclose(self) -> None:
        await self._http.aclose()
