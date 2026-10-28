"""add intel tables

Revision ID: a0b7f359108a
Revises:
Create Date: 2026-10-26 23:30:00.000000

The opportunity feed's first tables (inroad-docs
docs/architecture/opportunity-feed.md section 6), all in the `intel`
schema. profiles, matches and feedback hold user data and carry user_id;
opportunities and feed_cursors hold only public data.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a0b7f359108a"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "intel"
_TEXT_ARRAY = postgresql.ARRAY(sa.Text())
_EMPTY = sa.text("'{}'")
_NOW = sa.text("now()")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("target_roles", _TEXT_ARRAY, server_default=_EMPTY, nullable=False),
        sa.Column("skills", _TEXT_ARRAY, server_default=_EMPTY, nullable=False),
        sa.Column("location", sa.Text(), nullable=True),
        sa.Column("work_preference", _TEXT_ARRAY, server_default=_EMPTY, nullable=False),
        sa.Column("followed_domains", _TEXT_ARRAY, server_default=_EMPTY, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
        schema=SCHEMA,
    )
    op.create_table(
        "opportunities",
        sa.Column("signal_id", sa.UUID(), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("signal_type", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("claim_source", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("event_start", sa.Date(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.PrimaryKeyConstraint("signal_id"),
        schema=SCHEMA,
    )
    op.create_index(
        "opportunities_observed_idx", "opportunities", ["observed_at"], schema=SCHEMA
    )
    op.create_table(
        "matches",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("signal_id", sa.UUID(), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("reasons", _TEXT_ARRAY, server_default=_EMPTY, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.CheckConstraint(
            "kind in ('followed_company', 'hiring_fit')", name="matches_kind_check"
        ),
        sa.CheckConstraint("score >= 0 AND score <= 1", name="matches_score_check"),
        sa.ForeignKeyConstraint(
            ["signal_id"], ["intel.opportunities.signal_id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "signal_id", name="matches_user_signal_key"),
        schema=SCHEMA,
    )
    op.create_index(
        "matches_user_created_idx", "matches", ["user_id", "created_at"], schema=SCHEMA
    )
    op.create_index(
        "matches_user_domain_idx", "matches", ["user_id", "domain", "created_at"], schema=SCHEMA
    )
    op.create_index("matches_feed_idx", "matches", ["created_at", "id"], schema=SCHEMA)
    op.create_table(
        "feedback",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("match_id", sa.UUID(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.CheckConstraint(
            "action in ('seen', 'opened', 'researched', 'dismissed')",
            name="feedback_action_check",
        ),
        sa.ForeignKeyConstraint(["match_id"], ["intel.matches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("match_id", "action", name="feedback_match_action_key"),
        schema=SCHEMA,
    )
    op.create_index(
        "feedback_user_action_idx", "feedback", ["user_id", "action"], schema=SCHEMA
    )
    op.create_table(
        "feed_cursors",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("position_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_NOW, nullable=False),
        sa.PrimaryKeyConstraint("name"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    """Downgrade schema."""
    for table in ("feed_cursors", "feedback", "matches", "opportunities", "profiles"):
        op.drop_table(table, schema=SCHEMA)
