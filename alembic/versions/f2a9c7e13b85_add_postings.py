"""add postings

Revision ID: f2a9c7e13b85
Revises: e5b8c2d4a9f1
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f2a9c7e13b85"
down_revision: Union[str, Sequence[str], None] = "e5b8c2d4a9f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "intel"


def upgrade() -> None:
    op.create_table(
        "postings",
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("domain", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("board_token", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column(
            "locations",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column("workplace_type", sa.Text(), nullable=True),
        sa.Column("department", sa.Text(), nullable=True),
        sa.Column("employment_type", sa.Text(), nullable=True),
        sa.Column("country", sa.Text(), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "technologies",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("job_id"),
        schema=SCHEMA,
    )
    op.create_index("postings_first_seen_idx", "postings", ["first_seen_at"], schema=SCHEMA)
    op.create_index("postings_domain_idx", "postings", ["domain", "first_seen_at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("postings_domain_idx", table_name="postings", schema=SCHEMA)
    op.drop_index("postings_first_seen_idx", table_name="postings", schema=SCHEMA)
    op.drop_table("postings", schema=SCHEMA)
