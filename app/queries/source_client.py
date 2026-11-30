"""Which domains a public register named, read from inroad-sourcing with a
short-lived A-03 token. No redirects and no environment proxies, since
either would see the bearer token."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import httpx
from pydantic import BaseModel, ValidationError

from app.core.security.service_tokens import (
    ServiceTokenSigner,
    ServiceTokensNotConfigured,
    TokenProvider,
)
from app.core.settings import settings

SOURCING_AUDIENCE = "inroad-sourcing"
FEED_SCOPE = "signals:read"
FEED_PATH = "/v1/register-discoveries/feed"
FEED_LIMIT = 5000

# Which domains the given register sources named in the last `days` days.
SourceDomains = Callable[[frozenset[str], int], Awaitable[set[str]]]

# Which domains the given visa sponsor registers list.
VisaDomains = Callable[[frozenset[str]], Awaitable[set[str]]]
VISA_PATH = "/v1/visa-sponsors/domains"


class SourceDomainsError(Exception):
    """The register feed could not be read. A short reason, never a response
    body or a token."""


class _Item(BaseModel):
    domain: str


class _Feed(BaseModel):
    items: list[_Item]


class SourceDomainsClient:
    def __init__(
        self,
        base_url: str,
        tokens: TokenProvider,
        *,
        http: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        if not base_url.startswith(("https://", "http://")):
            raise SourceDomainsError("sourcing base URL must be http(s)")
        self._base_url = base_url.rstrip("/")
        self._tokens = tokens
        self._http = http or httpx.AsyncClient(
            timeout=timeout_seconds, follow_redirects=False, trust_env=False
        )

    async def domains(self, sources: frozenset[str], days: int) -> set[str]:
        found: set[str] = set()
        for source in sorted(sources):
            token = await self._tokens(audience=SOURCING_AUDIENCE, scope=FEED_SCOPE)
            try:
                response = await self._http.get(
                    f"{self._base_url}{FEED_PATH}",
                    params={"source": source, "days": days, "limit": FEED_LIMIT},
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.HTTPError as exc:
                raise SourceDomainsError(f"unreachable ({type(exc).__name__})") from None
            if response.status_code != 200:
                raise SourceDomainsError(f"status {response.status_code}")
            try:
                feed = _Feed.model_validate_json(response.content)
            except ValidationError:
                raise SourceDomainsError("unexpected response shape") from None
            found.update(item.domain.lower() for item in feed.items)
        return found

    async def aclose(self) -> None:
        await self._http.aclose()


class _VisaList(BaseModel):
    domains: list[str]


class VisaDomainsClient(SourceDomainsClient):
    async def visa_domains(self, registers: frozenset[str]) -> set[str]:
        found: set[str] = set()
        for register in sorted(registers):
            token = await self._tokens(audience=SOURCING_AUDIENCE, scope=FEED_SCOPE)
            try:
                response = await self._http.get(
                    f"{self._base_url}{VISA_PATH}",
                    params={"register": register, "limit": FEED_LIMIT},
                    headers={"Authorization": "Bearer " + token},
                )
            except httpx.HTTPError as exc:
                raise SourceDomainsError(f"unreachable ({type(exc).__name__})") from None
            if response.status_code != 200:
                raise SourceDomainsError(f"status {response.status_code}")
            try:
                listed = _VisaList.model_validate_json(response.content)
            except ValidationError:
                raise SourceDomainsError("unexpected response shape") from None
            found.update(d.lower() for d in listed.domains)
        return found


async def fetch_visa_domains(registers: frozenset[str]) -> set[str]:
    """The production VisaDomains: one client per call, closed after."""
    try:
        client = VisaDomainsClient(
            settings.sourcing_base_url,
            ServiceTokenSigner.from_settings(),
            timeout_seconds=settings.sourcing_timeout_seconds,
        )
    except ServiceTokensNotConfigured:
        raise SourceDomainsError("service tokens are not configured") from None
    try:
        return await client.visa_domains(registers)
    finally:
        await client.aclose()


async def fetch_source_domains(sources: frozenset[str], days: int) -> set[str]:
    """The production SourceDomains: one client per call, closed after."""
    try:
        client = SourceDomainsClient(
            settings.sourcing_base_url,
            ServiceTokenSigner.from_settings(),
            timeout_seconds=settings.sourcing_timeout_seconds,
        )
    except ServiceTokensNotConfigured:
        raise SourceDomainsError("service tokens are not configured") from None
    try:
        return await client.domains(sources, days)
    finally:
        await client.aclose()
