"""add profile years_experience and excluded_countries

Revision ID: d7a3f1c9e2b4
Revises: c4e2b8d1f6a3
Create Date: 2026-11-07 12:00:00.000000

The years a user has worked, worked out by inroad-api from their history,
so a staff-level hiring post is not matched to someone with three years,
and the countries a user never wants roles in.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7a3f1c9e2b4"
down_revision: Union[str, Sequence[str], None] = "c4e2b8d1f6a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "intel"


def upgrade() -> None:
    op.add_column(
        "profiles", sa.Column("years_experience", sa.Float(), nullable=True), schema=SCHEMA
    )
    op.add_column(
        "profiles",
        sa.Column(
            "excluded_countries",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("profiles", "excluded_countries", schema=SCHEMA)
    op.drop_column("profiles", "years_experience", schema=SCHEMA)
