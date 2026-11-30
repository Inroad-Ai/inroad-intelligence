"""Authenticated for its own scope; the user id names whose profile and
preferences personalize the results and is trusted only from inroad-api."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security.dependencies import caller_for
from app.core.security.service_auth import ServiceCaller, ServiceScope
from app.queries import service
from app.queries.schemas import QueryIn, QueryResults
from app.queries.source_client import (
    SourceDomains,
    VisaDomains,
    fetch_source_domains,
    fetch_visa_domains,
)

router = APIRouter(prefix="/v1", tags=["queries"])

_reader = caller_for(ServiceScope.QUERIES_READ)


def get_source_domains() -> SourceDomains:
    return fetch_source_domains


def get_visa_domains() -> VisaDomains:
    return fetch_visa_domains


@router.post("/query-results", response_model=QueryResults)
async def query_results(
    body: QueryIn,
    caller: ServiceCaller = Depends(_reader),
    db: AsyncSession = Depends(get_db),
    source_domains: SourceDomains = Depends(get_source_domains),
    visa_domains: VisaDomains = Depends(get_visa_domains),
) -> QueryResults:
    """Runs a catalog query's filters for one user, ranked for them."""
    return await service.run(db, body, source_domains, visa_domains)
