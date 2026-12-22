"""add ratings

Revision ID: c4e2b8d1f6a3
Revises: a0b7f359108a
Create Date: 2026-11-05 12:00:00.000000

A user's ratings of roles and companies, with the facts of what was rated
and never their profile, for learning their preferences (inroad-docs
inroad-docs docs/architecture/services/intelligence.md). User data: carries user_id.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4e2b8d1f6a3"
down_revision: Union[str, Sequence[str], None] = "a0b7f359108a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "intel"
_TEXT_ARRAY = postgresql.ARRAY(sa.Text())
_EMPTY = sa.text("'{}'")
_REASONS = (
    "wrong_stack",
    "wrong_location",
    "too_senior",
    "too_junior",
    "wrong_role",
    "not_this_company",
)


def upgrade() -> None:
    op.create_table(
        "ratings",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("rating_key", sa.Text(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("reasons", _TEXT_ARRAY, server_default=_EMPTY, nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("family", sa.Text(), nullable=True),
        sa.Column("skills", _TEXT_ARRAY, server_default=_EMPTY, nullable=False),
        sa.Column("country", sa.Text(), nullable=True),
        sa.Column("workplace", sa.Text(), nullable=True),
        sa.Column("level", sa.Text(), nullable=True),
        sa.Column("rated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("verdict IN ('up', 'down')", name="ratings_verdict_check"),
        sa.CheckConstraint(
            "level IS NULL OR level IN ('junior', 'mid', 'senior', 'staff')",
            name="ratings_level_check",
        ),
        sa.CheckConstraint(
            "reasons <@ ARRAY[" + ", ".join(f"'{r}'" for r in _REASONS) + "]::text[]",
            name="ratings_reasons_check",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "rating_key", name="ratings_user_key_key"),
        schema=SCHEMA,
    )
    op.create_index("ratings_user_idx", "ratings", ["user_id"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ratings_user_idx", table_name="ratings", schema=SCHEMA)
    op.drop_table("ratings", schema=SCHEMA)
