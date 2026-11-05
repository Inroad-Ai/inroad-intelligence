from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.ratings.constants import MAX_RATING_KEY, MAX_RATINGS, MAX_SKILLS, Level, Reason, Verdict


class RatingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating_key: str = Field(min_length=1, max_length=MAX_RATING_KEY)
    verdict: Verdict
    reasons: list[Reason] = Field(default_factory=list, max_length=len(Reason))
    domain: str = Field(min_length=1, max_length=253)
    family: str | None = Field(default=None, max_length=64)
    skills: list[str] = Field(default_factory=list, max_length=MAX_SKILLS)
    country: str | None = Field(default=None, max_length=2)
    workplace: str | None = Field(default=None, max_length=32)
    level: Level | None = None
    rated_at: datetime


class RatingsIn(BaseModel):
    """Every rating the user has: the copy here becomes exactly this."""

    model_config = ConfigDict(extra="forbid")

    ratings: list[RatingIn] = Field(default_factory=list, max_length=MAX_RATINGS)


class LearnedOut(BaseModel):
    value: str
    evidence: int


class PreferencesOut(BaseModel):
    avoid_domains: list[str] = Field(default_factory=list)
    avoid_skills: list[LearnedOut] = Field(default_factory=list)
    avoid_families: list[LearnedOut] = Field(default_factory=list)
    avoid_countries: list[LearnedOut] = Field(default_factory=list)
    avoid_workplaces: list[LearnedOut] = Field(default_factory=list)
    prefer_families: list[LearnedOut] = Field(default_factory=list)
    prefer_skills: list[LearnedOut] = Field(default_factory=list)
    level_shift: int = 0
    ratings: int = 0
    rated_down: int = 0
