"""add opportunity scored_at

Revision ID: f3c9a1d7b2e6
Revises: e5b8c2d4a9f1
Create Date: 2026-11-21 12:00:00.000000

Matching scores every opportunity not yet scored and marks it scored in the
same commit as its matches, so a run that fails partway leaves its
opportunities for the next run instead of losing them. Rows that exist
already were scored when they were read, so they start as scored.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f3c9a1d7b2e6"
down_revision: Union[str, Sequence[str], None] = "e5b8c2d4a9f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "intel"


def upgrade() -> None:
    op.add_column(
        "opportunities",
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.execute("UPDATE intel.opportunities SET scored_at = ingested_at")
    op.create_index(
        "opportunities_unscored_idx",
        "opportunities",
        ["observed_at", "signal_id"],
        schema=SCHEMA,
        postgresql_where=sa.text("scored_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("opportunities_unscored_idx", table_name="opportunities", schema=SCHEMA)
    op.drop_column("opportunities", "scored_at", schema=SCHEMA)
