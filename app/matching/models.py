from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, in_list
from app.matching.constants import FeedbackAction, MatchKind

MATCH_KINDS = tuple(kind.value for kind in MatchKind)
FEEDBACK_ACTIONS = tuple(action.value for action in FeedbackAction)


class Match(Base):
    """One opportunity chosen for one user, with why. At most one per
    (user, signal); inroad-api reads them in (created_at, id) order.
    `intent` is how strongly the company's recent evidence says it is hiring
    (app/matching/intent.py) and `evidence` that evidence, newest first:
    the alert is about the company, the signal is its lead item."""

    __tablename__ = "matches"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    signal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("intel.opportunities.signal_id", ondelete="RESTRICT"),
        nullable=False,
    )
    domain: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    reasons: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    intent: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(in_list("kind", MATCH_KINDS), name="matches_kind_check"),
        CheckConstraint("score >= 0 AND score <= 1", name="matches_score_check"),
        CheckConstraint(
            "intent IS NULL OR (intent >= 0 AND intent <= 1)", name="matches_intent_check"
        ),
        UniqueConstraint("user_id", "signal_id", name="matches_user_signal_key"),
        # Caps: a user's matches today, and per company over 30 days.
        Index("matches_user_created_idx", "user_id", "created_at"),
        Index("matches_user_domain_idx", "user_id", "domain", "created_at"),
        # inroad-api's keyset over every new match.
        Index("matches_feed_idx", "created_at", "id"),
    )


class Feedback(Base):
    """What a user did with a match. One row per (match, action); a
    dismissal suppresses that company for that user."""

    __tablename__ = "feedback"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    match_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("intel.matches.id", ondelete="CASCADE"), nullable=False
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(in_list("action", FEEDBACK_ACTIONS), name="feedback_action_check"),
        UniqueConstraint("match_id", "action", name="feedback_match_action_key"),
        Index("feedback_user_action_idx", "user_id", "action"),
    )
