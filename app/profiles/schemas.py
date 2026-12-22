"""The minimal profile snapshot inroad-api pushes: no resume text, history, contact details
or name (inroad-docs docs/architecture/services/intelligence.md).
Years of experience is one number inroad-api works out from the history;
excluded countries are the ISO codes of places the user never wants roles in."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class WorkPreference(StrEnum):
    remote = "remote"
    hybrid = "hybrid"
    onsite = "onsite"
    relocation = "relocation"


MAX_ROLE_CHARS = 200
MAX_SKILL_CHARS = 100
MAX_DOMAIN_CHARS = 253

Role = Annotated[str, StringConstraints(max_length=MAX_ROLE_CHARS)]
Skill = Annotated[str, StringConstraints(max_length=MAX_SKILL_CHARS)]
Domain = Annotated[str, StringConstraints(max_length=MAX_DOMAIN_CHARS)]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]


class ProfileIn(BaseModel):
    # Anything beyond the snapshot is refused, not silently dropped.
    model_config = ConfigDict(extra="forbid")

    target_roles: list[Role] = Field(default_factory=list, max_length=10)
    skills: list[Skill] = Field(default_factory=list, max_length=50)
    location: str | None = Field(default=None, max_length=200)
    work_preference: list[WorkPreference] = Field(default_factory=list, max_length=4)
    followed_domains: list[Domain] = Field(default_factory=list, max_length=500)
    years_experience: float | None = Field(default=None, ge=0, le=70)
    excluded_countries: list[CountryCode] = Field(default_factory=list, max_length=300)
