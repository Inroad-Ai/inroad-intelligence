from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Posting(Base):
    """An open job on a company's own ATS board, read from
    inroad-sourcing's jobs feed. Public fields as sourcing holds them, kept
    separate from `opportunities` because a posting is not a signal: it has
    a place, a contract and, where the board published one, the text that
    says which technologies the role wants. `first_seen_at` and
    `last_seen_at` are sourcing's, not this service's."""

    __tablename__ = "postings"

    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    board_token: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    locations: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    workplace_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    department: Mapped[str | None] = mapped_column(Text, nullable=True)
    employment_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    country: Mapped[str | None] = mapped_column(Text, nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Null when the board publishes no text for this job. Without it a
    # relevance breakdown cannot be computed, and says so rather than
    # guessing.
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The technologies the description names, worked out once here rather
    # than per reader: they do not depend on who is looking.
    technologies: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        # The feed is read oldest first by sourcing's own sighting time.
        Index("postings_first_seen_idx", "first_seen_at"),
        # One result per company, and a company's other open roles.
        Index("postings_domain_idx", "domain", "first_seen_at"),
    )
