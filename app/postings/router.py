from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security.dependencies import caller_for
from app.core.security.service_auth import ServiceCaller, ServiceScope
from app.postings import service
from app.postings.schemas import OpportunityIn, OpportunityPage

router = APIRouter(prefix="/v1", tags=["opportunities"])

_reader = caller_for(ServiceScope.MATCHES_READ)


@router.post("/opportunities", response_model=OpportunityPage)
async def list_opportunities(
    body: OpportunityIn,
    caller: ServiceCaller = Depends(_reader),
    db: AsyncSession = Depends(get_db),
) -> OpportunityPage:
    """Stored postings worth showing this person, best first, one per
    company, with what the posting asks for and what they have.

    A POST because the caller sends the profile with it: the page is open
    to every user, while a stored snapshot means they opted into alerts.
    Nothing is written, and no match or notification follows."""
    return await service.ranked(db, body)
