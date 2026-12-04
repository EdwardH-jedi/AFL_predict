"""0009_add_odds_provenance

Adds a nullable provenance column to odds_snapshots (source file / columns / timestamp caveat
for imported historical odds). Only this column; no data change.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("odds_snapshots", sa.Column("provenance", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("odds_snapshots", "provenance")
