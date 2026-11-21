from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Index, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Opportunity(Base):
    """A public signal from inroad-sourcing's feed, kept as read. No user
    data. `observed_at` is when sourcing wrote it; `is_current` is
    sourcing's assessment when it was read. `scored_at` is when it was
    scored against the opted-in users: empty until then, and set in the same
    commit as its matches, so a run that fails before committing leaves it
    for the next run."""

    __tablename__ = "opportunities"

    signal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    signal_type: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    claim_source: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # A new profile is scored against recent current opportunities.
        Index("opportunities_observed_idx", "observed_at"),
        # The few waiting to be scored, oldest first.
        Index(
            "opportunities_unscored_idx",
            "observed_at",
            "signal_id",
            postgresql_where=text("scored_at IS NULL"),
        ),
    )


class FeedCursor(Base):
    """How far a feed has been read: the newest `created_at` seen. Reads
    start a lookback before it, so a row that committed late is still seen."""

    __tablename__ = "feed_cursors"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    position_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
