from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, in_list
from app.ratings.constants import Level, Reason, Verdict

VERDICTS = tuple(v.value for v in Verdict)
LEVELS = tuple(level.value for level in Level)
REASONS = tuple(reason.value for reason in Reason)


class Rating(Base):
    """One user's rating of one role or company, with the facts of what was
    rated (never the user's profile). inroad-api owns the rating; this is
    its copy for learning, keyed by the API's own rating_key."""

    __tablename__ = "ratings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rating_key: Mapped[str] = mapped_column(Text, nullable=False)
    verdict: Mapped[str] = mapped_column(Text, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    family: Mapped[str | None] = mapped_column(Text, nullable=True)
    skills: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    country: Mapped[str | None] = mapped_column(Text, nullable=True)
    workplace: Mapped[str | None] = mapped_column(Text, nullable=True)
    level: Mapped[str | None] = mapped_column(Text, nullable=True)
    rated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(in_list("verdict", VERDICTS), name="ratings_verdict_check"),
        CheckConstraint(f"level IS NULL OR {in_list('level', LEVELS)}", name="ratings_level_check"),
        CheckConstraint(
            "reasons <@ ARRAY[" + ", ".join(f"'{r}'" for r in REASONS) + "]::text[]",
            name="ratings_reasons_check",
        ),
        UniqueConstraint("user_id", "rating_key", name="ratings_user_key_key"),
        Index("ratings_user_idx", "user_id"),
    )
