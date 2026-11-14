"""add match intent and evidence

Revision ID: e5b8c2d4a9f1
Revises: d7a3f1c9e2b4
Create Date: 2026-11-14 12:00:00.000000

A match becomes an alert about a company: how strongly its recent public
evidence says it is hiring, and that evidence (inroad-docs
proposals/hiring-intent-2026-11-07.md, section 5).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5b8c2d4a9f1"
down_revision: Union[str, Sequence[str], None] = "d7a3f1c9e2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "intel"


def upgrade() -> None:
    op.add_column("matches", sa.Column("intent", sa.Float(), nullable=True), schema=SCHEMA)
    op.add_column(
        "matches",
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        schema=SCHEMA,
    )
    op.create_check_constraint(
        "matches_intent_check",
        "matches",
        "intent IS NULL OR (intent >= 0 AND intent <= 1)",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("matches_intent_check", "matches", schema=SCHEMA)
    op.drop_column("matches", "evidence", schema=SCHEMA)
    op.drop_column("matches", "intent", schema=SCHEMA)
