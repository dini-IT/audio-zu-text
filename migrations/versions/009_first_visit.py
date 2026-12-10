# SPDX-License-Identifier: AGPL-3.0-only
"""Only newly created accounts start with the introduction."""
from alembic import op
import sqlalchemy as sa

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("first_visit", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("users", "first_visit", server_default=sa.true())


def downgrade():
    op.drop_column("users", "first_visit")
